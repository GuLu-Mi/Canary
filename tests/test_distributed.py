import asyncio
import os
import tempfile
import unittest
from pathlib import Path

from canary.adapters.mock import MockAdapter
from canary.db import Database
from canary.distributed import CollectorSyncService
from canary.event_bus import EventBus
from canary.reporting import ReportRenderer
from canary.schemas import SessionCreateRequest
from canary.services import SessionManager
from canary.settings import Settings


class FakeControlPlaneClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def post_json(self, path: str, payload: dict) -> dict:
        self.calls.append((path, payload))
        return {"ok": True}


class DistributedTests(unittest.TestCase):
    def test_collector_sync_service_uploads_pending_reports(self):
        asyncio.run(self._exercise_collector_sync())

    async def _exercise_collector_sync(self) -> None:
        keys = ["CANARY_MOCK", "CANARY_ROLE", "CANARY_CENTER_URL"]
        original = {key: os.environ.get(key) for key in keys}
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                os.environ["CANARY_MOCK"] = "1"
                os.environ["CANARY_ROLE"] = "collector"
                os.environ["CANARY_CENTER_URL"] = "http://control.local"
                settings = Settings.from_env(root)
                db = Database(settings.db_path)
                event_bus = EventBus()
                reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
                adapter = MockAdapter()
                manager = SessionManager(
                    settings=settings,
                    db=db,
                    adapter=adapter,
                    event_bus=event_bus,
                    reports=reports,
                )

                payload = SessionCreateRequest(
                    device_udid="MOCK-00008140",
                    bundle_id="com.demo.superapp",
                    session_name="待同步报告",
                    metrics=["cpu"],
                )
                session = db.create_session(payload, node_id=settings.node_id, node_name=settings.node_name)
                db.update_session_status(
                    session["id"],
                    status="finished",
                    started_at="2026-04-13T02:00:00+00:00",
                    ended_at="2026-04-13T02:00:10+00:00",
                )
                db.add_metric(session["id"], "cpu_usage", "process", 20.0, "%", {"pid": 1})
                db.add_metric_stream_event(session["id"], "sysmon", "started", ts="2026-04-13T02:00:01+00:00")
                db.add_metric_stream_event(session["id"], "sysmon", "interrupted", ts="2026-04-13T02:00:03+00:00")
                db.add_metric_stream_event(session["id"], "sysmon", "recovered", ts="2026-04-13T02:00:05+00:00")
                report_path = settings.reports_dir / f"{session['id']}.html"
                report_path.write_text("<html><body>待同步报告</body></html>", encoding="utf-8")
                db.mark_session_report_ready(session["id"], str(report_path), sample_count=1)

                sync_service = CollectorSyncService(
                    settings=settings,
                    db=db,
                    sessions=manager,
                    adapter_mode=adapter.mode,
                )
                fake_client = FakeControlPlaneClient()
                sync_service._client = fake_client

                await sync_service.sync_once()

                self.assertEqual([call[0] for call in fake_client.calls], ["/api/collector/heartbeat", "/api/collector/reports"])
                self.assertEqual(fake_client.calls[1][1]["session"]["session_name"], "待同步报告")
                self.assertEqual(fake_client.calls[1][1]["detail"]["metric_states"]["cpu_usage"]["stream_name"], "sysmon")
                self.assertEqual(fake_client.calls[1][1]["detail"]["metric_gaps"]["cpu_usage"][0]["reason"], "stream-interrupted")
                self.assertEqual(db.list_pending_shared_report_ids(), [])
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
