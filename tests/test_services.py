import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any

from canary.adapters.base import BaseMobileAdapter, JsonlStreamHandle, LineStreamHandle, StreamHandle
from canary.db import Database
from canary.event_bus import EventBus
from canary.reporting import ReportRenderer
from canary.schemas import AppInfo, DeviceInfo, SessionCreateRequest
from canary.services import SessionManager, SessionRunner
from canary.settings import Settings
from canary.utils import extract_app_energy_metric, extract_energy_gauge_key, utc_now


class FailingThenWorkingSysmonStream(JsonlStreamHandle):
    def __init__(self, payloads: list[dict[str, Any]] | None = None, *, failure_output: str | None = None) -> None:
        self.payloads = payloads or []
        self.failure_output = failure_output
        self._stop_event = asyncio.Event()

    async def iter_objects(self):
        if self.failure_output:
            return
        for payload in self.payloads:
            yield payload
        await self._stop_event.wait()

    async def stop(self) -> None:
        self._stop_event.set()

    def describe_exit(self) -> dict[str, Any]:
        return {
            "returncode": 1 if self.failure_output else 0,
            "recent_output": self.failure_output or "",
        }


class NoopLineStream(LineStreamHandle):
    async def iter_lines(self):
        if False:
            yield ""

    async def stop(self) -> None:
        return


class NoopHandle(StreamHandle):
    async def stop(self) -> None:
        return


class FlakySysmonAdapter(BaseMobileAdapter):
    mode = "test"

    def __init__(self, device: DeviceInfo) -> None:
        self.device = device
        self.sysmon_attempts = 0

    async def list_devices(self) -> list[DeviceInfo]:
        return [self.device]

    async def list_apps(self, device: DeviceInfo) -> list[AppInfo]:
        return [AppInfo(bundle_id="com.demo.superapp", name="Demo")]

    async def get_process_pid(self, device: DeviceInfo, bundle_id: str) -> int | None:
        return 4242

    async def get_battery_snapshot(self, device: DeviceInfo) -> dict[str, Any]:
        return {}

    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        self.sysmon_attempts += 1
        if self.sysmon_attempts == 1:
            return FailingThenWorkingSysmonStream(failure_output="DVT request interrupted while attaching sysmon")
        payload = {
            "pid": pid,
            "cpuUsage": 12.5,
            "physFootprint": 256 * 1024 * 1024,
            "memResidentSize": 180 * 1024 * 1024,
            "timestamp": utc_now().isoformat(),
        }
        return FailingThenWorkingSysmonStream(payloads=[payload])

    async def start_energy_stream(self, device: DeviceInfo, pid: int) -> LineStreamHandle:
        return NoopLineStream()

    async def start_network_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        return FailingThenWorkingSysmonStream(payloads=[])

    async def start_graphics_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        return FailingThenWorkingSysmonStream(payloads=[])

    async def start_tunneld(self) -> StreamHandle | None:
        return None

    async def tunneld_running(self) -> bool:
        return True


class SessionRunnerTests(unittest.TestCase):
    def test_parse_energy_log_with_pid_prefix(self):
        from canary.utils import try_parse_python_literal_fragment

        line = (
            "2026-04-12 11:55:11 test-host.local "
            "pymobiledevice3.cli.developer.dvt[38295] INFO "
            "{16093: {'energy.overhead': 0.0, 'energy.cost': 12.5}}"
        )

        payload = try_parse_python_literal_fragment(line)

        self.assertEqual(payload, {16093: {"energy.overhead": 0.0, "energy.cost": 12.5}})

    def test_extract_app_energy_metric_supports_nested_energy_payload(self):
        payload = {
            8667: {
                "energy.cost": 587.1839539419249,
                "energy.cpu.cost": 100.87286081388731,
            }
        }

        value, source_key = extract_app_energy_metric(payload)

        self.assertAlmostEqual(value or 0.0, 587.1839539419249)
        self.assertEqual(source_key, "8667.energy.cost")

    def test_extract_energy_gauge_key_supports_nested_payload(self):
        payload = {
            8667: {
                "kIDEGaugeSecondsSinceInitialQueryKey": 1062,
                "energy.cost": 587.1839539419249,
            }
        }

        gauge_key = extract_energy_gauge_key(payload)

        self.assertEqual(gauge_key, "1062")

    def test_app_energy_accumulation_deduplicates_same_gauge_key(self):
        asyncio.run(self._exercise_app_energy_dedup())

    async def _exercise_app_energy_dedup(self) -> None:
        runner = SessionRunner.__new__(SessionRunner)
        runner._app_energy_total = 0.0
        runner._app_energy_bucket_key = None
        runner._app_energy_bucket_max = 0.0
        runner._app_energy_bucket_payload = None
        runner.pid = 123

        emitted: list[float] = []

        async def fake_emit_metric(metric_name, value, unit, payload, *, scope="session"):
            emitted.append(float(value))

        runner._emit_metric = fake_emit_metric  # type: ignore[attr-defined]

        await runner._record_app_energy_sample(10.0, "42", {"tick": 1}, "energy.cost")
        await runner._record_app_energy_sample(0.0, "42", {"tick": 2}, "energy.cost")
        await runner._record_app_energy_sample(12.0, "42", {"tick": 3}, "energy.cost")
        self.assertEqual(emitted, [])

        await runner._record_app_energy_sample(5.0, "43", {"tick": 4}, "energy.cost")
        self.assertEqual(emitted, [12.0])

        await runner._flush_pending_app_energy()
        self.assertEqual(emitted, [12.0, 17.0])

    def test_sysmon_stream_retries_and_recovers_metrics(self):
        asyncio.run(self._exercise_retry_flow())

    async def _exercise_retry_flow(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(
                udid="TEST-DEVICE",
                name="Retry Device",
                product_version="18.0",
            )
            adapter = FlakySysmonAdapter(device)
            payload = SessionCreateRequest(
                device_udid=device.udid,
                bundle_id="com.demo.superapp",
                metrics=["cpu", "memory"],
                duration_sec=1,
            )
            session = db.create_session(payload)
            runner = SessionRunner(
                session_id=session["id"],
                request=payload,
                device=device,
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )

            task = asyncio.create_task(runner.run())
            await asyncio.wait_for(runner.finished_event.wait(), timeout=5)
            await task

            summary = db.metric_summary(session["id"])
            logs = db.list_logs(session["id"])

            self.assertGreater(adapter.sysmon_attempts, 1)
            self.assertIn("cpu_usage", summary)
            self.assertIn("phys_footprint_mb", summary)
            self.assertNotIn("virtual_size_mb", summary)
            self.assertTrue(any("retrying (1/3)" in log["message"] for log in logs))

    def test_session_detail_and_compare_hide_virtual_memory_metric(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(
                udid="TEST-DEVICE",
                name="Filter Device",
                product_version="18.0",
            )
            adapter = FlakySysmonAdapter(device)
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )

            left = db.create_session(
                SessionCreateRequest(
                    device_udid=device.udid,
                    bundle_id="com.demo.superapp",
                    metrics=["memory"],
                )
            )
            right = db.create_session(
                SessionCreateRequest(
                    device_udid=device.udid,
                    bundle_id="com.demo.superapp",
                    metrics=["memory"],
                )
            )

            db.add_metric(left["id"], "phys_footprint_mb", "process", 200.0, "MB", {"pid": 1})
            db.add_metric(left["id"], "virtual_size_mb", "process", 800.0, "MB", {"pid": 1})
            db.add_metric(right["id"], "phys_footprint_mb", "process", 240.0, "MB", {"pid": 1})
            db.add_metric(right["id"], "virtual_size_mb", "process", 900.0, "MB", {"pid": 1})

            detail = manager.get_session_detail(left["id"])
            comparison = manager.compare_sessions(left["id"], right["id"])

            self.assertIn("phys_footprint_mb", detail["summary"])
            self.assertIn("phys_footprint_mb", detail["metrics"])
            self.assertNotIn("virtual_size_mb", detail["summary"])
            self.assertNotIn("virtual_size_mb", detail["metrics"])
            self.assertIn("phys_footprint_mb", comparison["diff"])
            self.assertNotIn("virtual_size_mb", comparison["diff"])

    def test_report_chart_pads_leading_gap_with_zero(self):
        reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")

        chart = reports._chart(
            [
                {"ts": "2026-01-01T00:00:04+00:00", "value": 100.0},
                {"ts": "2026-01-01T00:00:08+00:00", "value": 200.0},
            ],
            {
                "started_at": "2026-01-01 08:00:00",
                "ended_at": "2026-01-01 08:00:10",
            },
            "MB",
        )

        self.assertTrue(chart["has_data"])
        self.assertEqual(len(str(chart["polyline"]).split()), 4)
        self.assertEqual(chart["min_text"], "100MB")
        self.assertEqual(chart["max_text"], "200MB")
