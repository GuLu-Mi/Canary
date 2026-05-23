from __future__ import annotations

import asyncio
import http.client
import json
import logging
import socket
from pathlib import Path
from typing import Any
from urllib import parse

from .db import Database
from .schemas import CollectorNodeHeartbeat, SessionSnapshot, SessionSummary, SharedSessionUploadRequest
from .services import SessionManager
from .settings import Settings
from .utils import utc_now_iso


logger = logging.getLogger(__name__)


class ControlPlaneClient:
    def __init__(self, settings: Settings) -> None:
        if not settings.center_url:
            raise ValueError("center_url is required")
        self.settings = settings
        self.base_url = settings.center_url.rstrip("/")

    async def post_json(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(self._post_json_blocking, path, payload)

    def _post_json_blocking(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=True).encode("utf-8")
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
        }
        if self.settings.agent_token:
            headers["X-Agent-Token"] = self.settings.agent_token
        url = parse.urlsplit(f"{self.base_url}{path}")
        request_path = url.path or "/"
        if url.query:
            request_path = f"{request_path}?{url.query}"
        connection_cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        connection = connection_cls(url.hostname, url.port, timeout=15)
        try:
            connection.request("POST", request_path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read().decode("utf-8", errors="replace")
            if response.status >= 400:
                raise RuntimeError(f"{response.status}: {raw or response.reason}")
        except (OSError, http.client.HTTPException) as exc:
            raise RuntimeError(str(exc)) from exc
        finally:
            connection.close()
        if not raw.strip():
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {"raw": raw}


class CollectorSyncService:
    def __init__(
        self,
        *,
        settings: Settings,
        db: Database,
        sessions: SessionManager,
        adapter_mode: str,
    ) -> None:
        self.settings = settings
        self.db = db
        self.sessions = sessions
        self.adapter_mode = adapter_mode
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._client = ControlPlaneClient(settings) if settings.shared_reports_enabled else None

    async def start(self) -> None:
        if self._client is None or self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="collector-sync")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.sync_once()
            except Exception as exc:
                cause = exc.__cause__
                if isinstance(cause, (ConnectionRefusedError, ConnectionResetError, OSError)):
                    logger.warning(
                        "无法连接到中心服务 (%s)，将在下次周期重试",
                        self._client.base_url if self._client else "unknown",
                    )
                else:
                    logger.warning("Collector sync cycle failed: %s", exc, exc_info=True)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=max(self.settings.node_heartbeat_interval_sec, 5),
                )
            except asyncio.TimeoutError:
                continue

    async def sync_once(self) -> None:
        if self._client is None:
            return
        await self._send_heartbeat()
        await self._upload_pending_reports(limit=5)

    def _heartbeat_model(self) -> CollectorNodeHeartbeat:
        return CollectorNodeHeartbeat(
            node_id=self.settings.node_id,
            node_name=self.settings.node_name,
            host_name=socket.gethostname().removesuffix(".local"),
            role=self.settings.role,
            adapter_mode=self.adapter_mode,
            device_count=len(self.db.list_known_devices()),
            running_session_count=self.db.count_active_sessions(),
            status="online",
            last_seen_at=utc_now_iso(),
            raw={
                "app_name": self.settings.app_name,
                "collection_enabled": self.settings.collection_enabled,
                "shared_reports_enabled": self.settings.shared_reports_enabled,
            },
        )

    async def _send_heartbeat(self) -> None:
        if self._client is None:
            return
        heartbeat = self._heartbeat_model()
        await self._client.post_json("/api/collector/heartbeat", heartbeat.model_dump())

    async def _upload_pending_reports(self, *, limit: int) -> None:
        if self._client is None:
            return
        for session_id in self.db.list_pending_shared_report_ids(limit=limit):
            payload = self._build_report_payload(session_id)
            if payload is None:
                continue
            try:
                await self._client.post_json("/api/collector/reports", payload)
            except Exception as exc:
                logger.warning("Failed to upload shared report for %s: %s", session_id, exc)
                continue
            self.db.mark_session_shared_synced(session_id)

    def _build_report_payload(self, session_id: str) -> dict[str, Any] | None:
        # 使用 get_session_raw 获取原始 UTC 时间戳，避免 started_at / ended_at
        # 被 format_beijing_time 格式化后，Control Plane 再次格式化导致双重偏移。
        session = self.db.get_session_raw(session_id)
        if not session:
            return None
        report_path_text = session.get("report_html_path")
        if not report_path_text:
            return None
        report_path = Path(report_path_text)
        if not report_path.is_file():
            logger.warning("Report file missing for shared upload: %s", report_path)
            return None
        try:
            report_html = report_path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("Failed to read report %s: %s", report_path, exc)
            return None

        detail = self.sessions.get_session_detail(session_id)
        upload = SharedSessionUploadRequest(
            node=self._heartbeat_model(),
            session=SessionSummary.model_validate(session),
            detail=SessionSnapshot(
                summary=detail.get("summary") or {},
                metrics=detail.get("metrics") or {},
                metric_gaps=detail.get("metric_gaps") or {},
                metric_states=detail.get("metric_states") or {},
                logs=detail.get("logs") or [],
                alerts=detail.get("alerts") or [],
            ),
            report_html=report_html,
        )
        return upload.model_dump()
