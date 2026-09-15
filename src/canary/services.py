from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from .adapters.base import BaseMobileAdapter, AdapterError, ForegroundAppError, TunnelRequiredError, DeveloperServicesError
from .adapters.registry import ProviderRegistry
from .adapters.ios import IOSProvider
from .metric_catalog import is_comparable
from .chart_metadata import build_metric_chart_metadata
from .db import Database
from .event_bus import EventBus
from .reporting import ReportRenderer
from .schemas import AppInfo, AppMetadataResponse, DeviceInfo, CaptureRequest, CapturePlan, ForegroundAppResponse
from .session_runner import SessionRunner as _SessionRunner
from .settings import Settings
from .utils import format_tunneld_command, utc_now_iso

logger = logging.getLogger(__name__)


class SessionManager:
    _DEVICE_CACHE_TTL = 5.0  # seconds

    def __init__(
        self,
        *,
        settings: Settings,
        db: Database,
        adapter: BaseMobileAdapter,
        registry: ProviderRegistry | None = None,
        event_bus: EventBus,
        reports: ReportRenderer,
    ) -> None:
        self.settings = settings
        self.db = db
        self.adapter = adapter
        self.registry = registry or ProviderRegistry([IOSProvider(adapter, settings)])
        self.event_bus = event_bus
        self.reports = reports
        self._runners: dict[str, _SessionRunner] = {}
        self._lock = asyncio.Lock()
        self._devices_cache: list[DeviceInfo] | None = None
        self._devices_cache_at: float = 0.0
        self._app_names: dict[str, dict[str, str]] = {}
        self._starting_capture = False
        self._catalog_lock = asyncio.Lock()
        self._metadata_tasks: set[asyncio.Task] = set()

    async def discover(self, *, force: bool = False):
        result = await self.registry.discover(force=force)
        self.db.upsert_devices(result.devices)
        return result

    async def refresh_devices(self, *, force: bool = False) -> list[DeviceInfo]:
        return (await self.discover(force=force)).devices

    async def list_apps(self, device_id: str):
        device = await self.get_device(device_id)
        provider = self.registry.for_device(device_id)
        if device.platform == "android" and hasattr(provider, "catalog"):
            async with self._catalog_lock:
                active = self._starting_capture or any(not runner.finished_event.is_set() for runner in self._runners.values())
                response = await provider.catalog.list_apps(device, enrich_names=not active)
                response.names_loading = provider.catalog.names_loading(device_id)
                return response
        return await provider.list_apps(device)

    async def app_metadata(self, device_id: str, app_id: str, user_id: int | None = None):
        device = await self.get_device(device_id)
        fallback = AppMetadataResponse(
            app=AppInfo(app_id=app_id, name=app_id, user_id=user_id, name_source="package_fallback"),
            state="unavailable", message="采集期间暂停应用名称读取",
        )
        async with self._catalog_lock:
            if self._starting_capture or any(not r.finished_event.is_set() for r in self._runners.values()):
                return fallback
            task = asyncio.create_task(self.registry.for_device(device_id).app_metadata(device, app_id, user_id))
            self._metadata_tasks.add(task)
        try:
            return await task
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            return fallback  # The collector cancelled the child, not this request.
        finally:
            self._metadata_tasks.discard(task)

    async def _pause_app_metadata(self):
        tasks = list(self._metadata_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def foreground_app(self, device_id: str) -> ForegroundAppResponse:
        source = None
        try:
            async with asyncio.timeout(10):
                device = await self.get_device(device_id)
                source = "android.activity_manager" if device.platform == "android" else "ios.dvt.proclist"
                if device.state != "ready":
                    raise ForegroundAppError("needs_action", "device_not_ready", "请连接并解锁设备，完成 USB 调试授权或信任此电脑")
                if self._starting_capture or any(not r.finished_event.is_set() for r in self._runners.values()):
                    raise ForegroundAppError("needs_action", "collection_active", "请先停止当前采集再检测应用")
                app = await self.registry.for_device(device_id).foreground_app(device)
                return ForegroundAppResponse(device_id=device_id, status="detected", app=app, source=source, checked_at=utc_now_iso())
        except ForegroundAppError as exc:
            status, reason, message = exc.status, exc.reason_code, str(exc)
        except TunnelRequiredError:
            status, reason, message = "needs_action", "ios_tunnel_required", "请先启动 iOS 开发服务隧道，再重新检测"
        except DeveloperServicesError:
            status, reason, message = "needs_action", "developer_services_unavailable", "请开启开发者模式并检查开发服务连接"
        except TimeoutError:
            status, reason, message = "error", "detection_timeout", "检测超时，请检查设备连接后重试"
        except (AdapterError, OSError, RuntimeError) as exc:
            logger.info("Foreground detection unavailable for %s: %s", device_id, exc)
            status, reason, message = "error", "device_query_failed", "无法读取当前应用，请检查设备连接后重试"
        return ForegroundAppResponse(device_id=device_id, status=status, reason_code=reason, message=message, source=source, checked_at=utc_now_iso())

    async def capabilities(self, device_id: str, app_id: str, user_id: int | None = None, process_pid: int | None = None):
        device = await self.get_device(device_id)
        return await self.registry.for_device(device_id).capabilities(device, app_id, user_id, process_pid=process_pid)

    async def get_device(self, device_id: str) -> DeviceInfo:
        devices = await self.refresh_devices()
        for device in devices:
            if device.device_id == device_id:
                return device
        raise LookupError(f"设备未找到，请刷新设备列表：{device_id}")

    async def preflight(self, request: CaptureRequest) -> CapturePlan:
        await self.get_device(request.device_id)
        plan = await self.registry.for_device(request.device_id).preflight(request)
        if set(request.thresholds) - {d.metric_id for d in plan.definitions}:
            raise ValueError("告警阈值包含当前未采集的指标")
        return plan

    async def start_session(self, payload: CaptureRequest) -> dict[str, Any]:
        async with self._lock:
            if any(not runner.finished_event.is_set() for runner in self._runners.values()):
                raise ValueError("已有采集任务正在运行，请先停止当前任务")
            self._starting_capture = True
            try:
                async with self._catalog_lock:
                    await self._pause_app_metadata()
                # Verify the connection and app identity; samplers report source
                # availability after the live page opens.
                await self.discover(force=True)
                provider = self.registry.for_device(payload.device_id)
                if hasattr(provider, "catalog"):
                    async with self._catalog_lock:
                        await provider.catalog.pause_names(payload.device_id)
                plan = await self.preflight(payload)
                collector = await provider.create_collector(plan)
            finally:
                self._starting_capture = False
            session = self.db.create_session(payload, app_name=plan.app.name, device_name=plan.device.name, plan=plan)
            runner = _SessionRunner(
                session_id=session["id"],
                request=payload,
                plan=plan,
                settings=self.settings,
                db=self.db,
                collector=collector,
                event_bus=self.event_bus,
                reports=self.reports,
            )
            self._runners[runner.session_id] = runner
            runner.task = asyncio.create_task(runner.run())
            runner.task.add_done_callback(lambda _: self._runners.pop(runner.session_id, None))
        return self.db.get_session(runner.session_id) or session

    async def shutdown(self):
        await self._pause_app_metadata()
        runners = list(self._runners.values())
        for runner in runners:
            runner.request_stop()
        if runners:
            await asyncio.gather(*(runner.wait_stopped(12) for runner in runners))
        for provider in self.registry.providers:
            if hasattr(provider, "catalog"):
                await provider.catalog.close()
        self.db.flush()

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

        artifacts = self.db.list_artifacts(session_id)
        deleted = self.db.delete_session(session_id)
        if not deleted:
            raise RuntimeError(f"Unknown session {session_id}")

        self._cleanup_session_files(session_id, artifacts)
        return {"id": session_id, "deleted": True}

    async def start_tunneld(self) -> bool:
        handle = await self.adapter.start_tunneld()
        return handle is not None

    async def tunneld_running(self) -> bool:
        return await self.adapter.tunneld_running()

    def tunneld_command(self) -> str:
        return format_tunneld_command(self.settings.pymobiledevice3_python)

    def get_session_detail(self, session_id: str, *, limit_per_metric: int | None = None) -> dict[str, Any]:
        session = self.db.get_session(session_id)
        if not session:
            raise RuntimeError(f"Unknown session {session_id}")
        metrics = self.db.metric_series(session_id, limit_per_metric=limit_per_metric, slim=True)
        metric_gaps, metric_states = build_metric_chart_metadata(
            session,
            metrics,
            self.db.list_metric_stream_events(session_id),
            definitions=self.db.get_metric_definitions(session_id),
        )
        return {
            "session": session,
            "definitions": [d.model_dump() for d in self.db.get_metric_definitions(session_id)],
            "memory_breakdown": self.memory_breakdown(session_id),
            "summary": self.db.metric_summary(session_id),
            "metrics": metrics,
            "metric_gaps": metric_gaps,
            "metric_states": metric_states,
            "logs": self.db.list_logs(session_id),
            "alerts": self.db.list_alerts(session_id),
            "live": session_id in self._runners and not self._runners[session_id].stop_event.is_set(),
        }

    def list_sessions(self, limit: int | None = 100) -> list[dict[str, Any]]:
        return self.db.list_sessions(limit=limit)

    def _cleanup_session_files(self, session_id: str, artifacts: list[dict[str, Any]]) -> None:
        paths = {Path(item["path"]) for item in artifacts if item.get("path")}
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

    def memory_breakdown(self, session_id):
        points = self.db.metric_series(session_id, limit_per_metric=1).get("android_pss_mib", [])
        for point in reversed(points):
            values = point["payload"].get("breakdown_mib")
            if values:
                return {"ts": point["ts"], "values": values}
        return None

    def compare_sessions(self, left: str, right: str) -> dict[str, Any]:
        lhs_session, rhs_session = self.db.get_session(left), self.db.get_session(right)
        if not lhs_session or not rhs_session:
            raise LookupError("会话不存在")
        left_summary = self.db.metric_summary(left)
        right_summary = self.db.metric_summary(right)
        left_defs = {d.metric_id: d for d in self.db.get_metric_definitions(left)}
        right_defs = {d.metric_id: d for d in self.db.get_metric_definitions(right)}
        diff = {}
        for metric_id in sorted(set(left_summary) | set(right_summary)):
            lhs, rhs = left_summary.get(metric_id, {}), right_summary.get(metric_id, {})
            comparable = (
                metric_id in left_defs
                and metric_id in right_defs
                and is_comparable(left_defs[metric_id], right_defs[metric_id], lhs_session["platform"], rhs_session["platform"])
            )

            def delta(key):
                return rhs[key] - lhs[key] if comparable and lhs.get(key) is not None and rhs.get(key) is not None else None

            diff[metric_id] = {
                "left_avg": lhs.get("avg"),
                "right_avg": rhs.get("avg"),
                "left_max": lhs.get("max"),
                "right_max": rhs.get("max"),
                "avg_delta": delta("avg"),
                "max_delta": delta("max"),
                "comparable": comparable,
                "reason": None if comparable else "平台、来源或统计范围不同，请分别查看",
            }
        return {"left": lhs_session, "right": rhs_session, "diff": diff}
