from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from .adapters.base import BaseMobileAdapter
from .chart_metadata import build_metric_chart_metadata
from .db import Database
from .event_bus import EventBus
from .reporting import ReportRenderer
from .schemas import DeviceInfo, SessionCreateRequest
from .session_runner import SessionRunner, _filter_metric_mapping
from .settings import Settings

logger = logging.getLogger(__name__)

# Re-export for backward compatibility: existing code that does
# ``from canary.services import SessionRunner`` keeps working.
__all__ = ["SessionManager", "SessionRunner"]


class SessionManager:
    _DEVICE_CACHE_TTL = 5.0  # seconds

    def __init__(
        self,
        *,
        settings: Settings,
        db: Database,
        adapter: BaseMobileAdapter,
        event_bus: EventBus,
        reports: ReportRenderer,
    ) -> None:
        self.settings = settings
        self.db = db
        self.adapter = adapter
        self.event_bus = event_bus
        self.reports = reports
        self._runners: dict[str, SessionRunner] = {}
        self._lock = asyncio.Lock()
        self._devices_cache: list[DeviceInfo] | None = None
        self._devices_cache_at: float = 0.0

    def _ensure_collection_enabled(self) -> None:
        if not self.settings.collection_enabled:
            raise RuntimeError("当前节点为中心平台模式，不提供本机设备采集能力")

    async def refresh_devices(self) -> list[DeviceInfo]:
        self._ensure_collection_enabled()
        now = time.monotonic()
        if self._devices_cache is not None and (now - self._devices_cache_at) < self._DEVICE_CACHE_TTL:
            return self._devices_cache
        devices = await self.adapter.list_devices()
        self.db.upsert_devices(devices)
        self._devices_cache = devices
        self._devices_cache_at = now
        return devices

    @staticmethod
    def _requires_dvt(payload: SessionCreateRequest) -> bool:
        return any(metric in {"cpu", "memory", "network", "fps", "energy", "battery"} for metric in payload.metrics)

    async def list_apps(self, udid: str) -> list[dict[str, Any]]:
        self._ensure_collection_enabled()
        device = await self.get_device(udid)
        apps = await self.adapter.list_apps(device)
        return [app.model_dump() for app in apps]

    async def get_device(self, udid: str) -> DeviceInfo:
        self._ensure_collection_enabled()
        devices = await self.refresh_devices()
        for device in devices:
            if device.udid == udid:
                return device
        raise RuntimeError(f"Device not found: {udid}")

    async def start_session(self, payload: SessionCreateRequest) -> dict[str, Any]:
        self._ensure_collection_enabled()
        if self._requires_dvt(payload) and not payload.bundle_id:
            raise RuntimeError("在收集 CPU、内存、网络、屏幕帧率和耗电时，需提供 bundle_id，请确保已勾选应用")
        device = await self.get_device(payload.device_udid)

        if self._requires_dvt(payload):
            ios_major = device.ios_major
            if ios_major is not None and ios_major >= 17 and not await self.adapter.tunneld_running():
                raise RuntimeError(
                    "会话需要通过隧道获取 iOS 开发服务，但隧道功能并未运行。\n"
                    "请先在终端中运行此命令：\n"
                    "sudo python3 -m pymobiledevice3 remote tunneld"
                )
        session = self.db.create_session(
            payload,
            node_id=self.settings.node_id,
            node_name=self.settings.node_name,
            source_type="local",
        )
        runner = SessionRunner(
            session_id=session["id"],
            request=payload,
            device=device,
            settings=self.settings,
            db=self.db,
            adapter=self.adapter,
            event_bus=self.event_bus,
            reports=self.reports,
        )
        async with self._lock:
            runner.task = asyncio.create_task(runner.run())
            self._runners[runner.session_id] = runner
            runner.task.add_done_callback(lambda _: self._runners.pop(runner.session_id, None))
        return self.db.get_session(runner.session_id) or session

    async def stop_session(self, session_id: str) -> dict[str, Any]:
        runner = self._runners.get(session_id)
        if runner:
            runner.request_stop()
        return self.db.get_session(session_id) or {"id": session_id}

    def touch_session_heartbeat(self, session_id: str) -> dict[str, Any]:
        session = self.db.get_session(session_id)
        if not session:
            raise RuntimeError(f"Unknown session {session_id}")
        runner = self._runners.get(session_id)
        if runner:
            runner.mark_client_activity()
        return {
            "id": session_id,
            "status": session["status"],
            "live": session_id in self._runners and not self._runners[session_id].stop_event.is_set(),
        }

    async def delete_session(self, session_id: str) -> dict[str, Any]:
        session = self.db.get_session(session_id)
        if not session:
            raise RuntimeError(f"Unknown session {session_id}")

        runner = self._runners.get(session_id)
        if runner:
            runner.request_stop()
            stopped = await runner.wait_stopped(timeout=5.0)
            if not stopped:
                raise RuntimeError("会话仍在停止中，请稍后再试")

        legacy_artifacts = self.db.list_artifacts(session_id)
        deleted = self.db.delete_session(session_id)
        if not deleted:
            raise RuntimeError(f"Unknown session {session_id}")

        self._cleanup_session_files(session_id, legacy_artifacts)
        return {"id": session_id, "deleted": True}

    async def start_tunneld(self) -> bool:
        self._ensure_collection_enabled()
        handle = await self.adapter.start_tunneld()
        return handle is not None

    async def tunneld_running(self) -> bool:
        return await self.adapter.tunneld_running()

    def get_session_detail(self, session_id: str, *, limit_per_metric: int | None = None) -> dict[str, Any]:
        session = self.db.get_session(session_id)
        if not session:
            raise RuntimeError(f"Unknown session {session_id}")
        metrics = _filter_metric_mapping(self.db.metric_series(session_id, limit_per_metric=limit_per_metric, slim=True))
        metric_gaps, metric_states = build_metric_chart_metadata(
            session,
            metrics,
            self.db.list_metric_stream_events(session_id),
        )
        snapshot_gaps, snapshot_states = self.db.metric_chart_snapshot(session_id)
        if snapshot_gaps or snapshot_states:
            metric_gaps = snapshot_gaps
            metric_states = snapshot_states
        return {
            "session": session,
            "summary": _filter_metric_mapping(self.db.metric_summary(session_id)),
            "metrics": metrics,
            "metric_gaps": metric_gaps,
            "metric_states": metric_states,
            "logs": self.db.list_logs(session_id),
            "alerts": self.db.list_alerts(session_id),
            "live": session_id in self._runners and not self._runners[session_id].stop_event.is_set(),
        }

    def list_sessions(self, limit: int | None = 100) -> list[dict[str, Any]]:
        return self.db.list_sessions(limit=limit)

    def _cleanup_session_files(self, session_id: str, legacy_artifacts: list[dict[str, Any]]) -> None:
        paths = {Path(item["path"]) for item in legacy_artifacts if item.get("path")}
        report_path = self.db.get_session_report_path(session_id)
        if report_path:
            paths.add(Path(report_path))
        else:
            paths.add(self.settings.reports_dir / f"{session_id}.html")
        paths.add(self.settings.artifacts_dir / "crashes" / session_id)
        paths.add(self.settings.artifacts_dir / "pcap" / f"{session_id}.pcap")

        for path in sorted(paths, key=lambda item: len(item.parts), reverse=True):
            if not path.exists():
                continue
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
                continue
            with contextlib.suppress(Exception):
                path.unlink()

    def compare_sessions(self, left: str, right: str) -> dict[str, Any]:
        left_summary = _filter_metric_mapping(self.db.metric_summary(left))
        right_summary = _filter_metric_mapping(self.db.metric_summary(right))
        metrics = sorted(set(left_summary) | set(right_summary))
        diff: dict[str, Any] = {}
        for metric_name in metrics:
            lhs = left_summary.get(metric_name, {})
            rhs = right_summary.get(metric_name, {})
            diff[metric_name] = {
                "left_avg": lhs.get("avg"),
                "right_avg": rhs.get("avg"),
                "left_max": lhs.get("max"),
                "right_max": rhs.get("max"),
                "avg_delta": (rhs.get("avg") or 0) - (lhs.get("avg") or 0),
                "max_delta": (rhs.get("max") or 0) - (lhs.get("max") or 0),
            }
        return {
            "left": self.db.get_session(left),
            "right": self.db.get_session(right),
            "diff": diff,
        }
