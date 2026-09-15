from helpers import add_sample, create_test_session
import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any

from canary.adapters.base import BaseMobileAdapter, JsonlStreamHandle, LineStreamHandle, StreamHandle
from canary.db import Database
from canary.event_bus import EventBus
from canary.reporting import ReportRenderer
from canary.schemas import AppInfo, DeviceInfo, CaptureRequest
from canary.services import SessionManager
from canary.session_runner import SessionRunner
from canary.collectors.ios import IOSCollector
from canary.metric_catalog import ios_definitions
from canary.schemas import CapturePlan, ProcessTarget
from canary.settings import Settings
from canary.utils import extract_app_energy_metric, extract_energy_gauge_key, utc_now


def cpu_counter_payloads(payload):
    return [{
        **payload, "uniqueID": 1, "cpuTotalUser": round(payload["cpuUsage"] * index * 1e7),
        "cpuTotalSystem": 0, "procAge": (10 + index) * 1_000_000_000,
        "snapshot_sequence": index,
    } for index in (1, 2)]


class FailingThenWorkingSysmonStream(JsonlStreamHandle):
    def __init__(self, payloads: list[dict[str, Any]] | None = None, *, failure_output: str | None = None) -> None:
        self.payloads = payloads or []
        self.failure_output = failure_output
        self._stop_event = asyncio.Event()

    async def iter_objects(self):
        if self.failure_output:
            return
        for payload in self.payloads:
            yield {**payload, "received_monotonic_ns": time.monotonic_ns()}
        await self._stop_event.wait()

    async def stop(self) -> None:
        self._stop_event.set()

    def describe_exit(self) -> dict[str, Any]:
        return {
            "returncode": 1 if self.failure_output else 0,
            "recent_output": self.failure_output or "",
        }


class EndingSysmonStream(JsonlStreamHandle):
    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self.payloads = payloads

    async def iter_objects(self):
        for payload in self.payloads:
            yield {**payload, "received_monotonic_ns": time.monotonic_ns()}

    async def stop(self) -> None:
        return

    def describe_exit(self) -> dict[str, Any]:
        return {"returncode": 0, "recent_output": ""}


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
        return [AppInfo(app_id="com.demo.superapp", name="Demo")]

    async def get_process_pid(self, device: DeviceInfo, app_id: str) -> int | None:
        return 4242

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
        return FailingThenWorkingSysmonStream(payloads=cpu_counter_payloads(payload))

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


class RecoveringAfterProgressSysmonAdapter(FlakySysmonAdapter):
    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        self.sysmon_attempts += 1
        payload = {
            "pid": pid,
            "cpuUsage": 12.5 * self.sysmon_attempts,
            "physFootprint": 256 * 1024 * 1024,
            "memResidentSize": 180 * 1024 * 1024,
            "timestamp": utc_now().isoformat(),
        }
        if self.sysmon_attempts == 1:
            return EndingSysmonStream(cpu_counter_payloads(payload))
        return FailingThenWorkingSysmonStream(payloads=cpu_counter_payloads(payload))


class AlwaysFailingSysmonAdapter(FlakySysmonAdapter):
    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        self.sysmon_attempts += 1
        return FailingThenWorkingSysmonStream(failure_output="sysmon attach never produced a sample")


def make_runner(*, session_id, request, device, settings, db, adapter, event_bus, reports):
    plan = CapturePlan(device=device, app=AppInfo(app_id=request.app_id, name=request.app_id), target=ProcessTarget(pid=4242, process_name=request.app_id), definitions=ios_definitions(request.groups))
    return SessionRunner(session_id=session_id, request=request, plan=plan, settings=settings, db=db, collector=IOSCollector(plan, adapter, settings), event_bus=event_bus, reports=reports)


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
        runner = IOSCollector.__new__(IOSCollector)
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
            device = DeviceInfo(cpu_core_count=1,
                device_id="TEST-DEVICE",
                name="Retry Device",
                os_version="18.0",
            )
            adapter = FlakySysmonAdapter(device)
            payload = CaptureRequest(
                device_id=device.device_id,
                app_id="com.demo.superapp",
                groups=["cpu", "memory"],
                duration_sec=1,
            )
            session = create_test_session(db, payload)
            runner = make_runner(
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
            stream_events = db.list_metric_stream_events(session["id"])

            self.assertGreater(adapter.sysmon_attempts, 1)
            self.assertIn("cpu_usage", summary)
            self.assertIn("phys_footprint_mb", summary)
            self.assertNotIn("virtual_size_mb", summary)
            self.assertTrue(any("retrying in" in log["message"] for log in logs))
            self.assertIn("starting", [event["event_type"] for event in stream_events])
            self.assertIn("gap", [event["event_type"] for event in stream_events])
            self.assertNotIn("unsupported", [event["event_type"] for event in stream_events])

    def test_sysmon_stream_interruption_after_progress_creates_gap_events(self):
        asyncio.run(self._exercise_retry_gap_after_progress())

    async def _exercise_retry_gap_after_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(cpu_core_count=1, device_id="TEST-DEVICE", name="Gap Runner", os_version="18.0")
            adapter = RecoveringAfterProgressSysmonAdapter(device)
            payload = CaptureRequest(
                device_id=device.device_id,
                app_id="com.demo.superapp",
                groups=["cpu"],
                duration_sec=1,
            )
            session = create_test_session(db, payload)
            runner = make_runner(
                session_id=session["id"],
                request=payload,
                device=device,
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )

            task = asyncio.create_task(runner.run())
            await asyncio.wait_for(runner.finished_event.wait(), timeout=5)
            await task

            detail = manager.get_session_detail(session["id"])
            event_types = [event["event_type"] for event in db.list_metric_stream_events(session["id"])]

            self.assertGreaterEqual(adapter.sysmon_attempts, 2)
            self.assertIn("gap", event_types)
            self.assertIn("collecting", event_types)
            self.assertEqual(detail["summary"]["cpu_usage"]["count"], 2)
            self.assertEqual(detail["metric_gaps"]["cpu_usage"][0]["reason"], "gap")
            self.assertIsNotNone(detail["metric_gaps"]["cpu_usage"][0]["end_ts"])

    def test_sysmon_retries_until_capture_stops_without_marking_transient_failure_unsupported(self):
        asyncio.run(self._exercise_retry_before_first_sample())

    async def _exercise_retry_before_first_sample(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(cpu_core_count=1, device_id="TEST-DEVICE", name="Failed Runner", os_version="18.0")
            adapter = AlwaysFailingSysmonAdapter(device)
            payload = CaptureRequest(
                device_id=device.device_id,
                app_id="com.demo.superapp",
                groups=["cpu"],
                duration_sec=1,
            )
            session = create_test_session(db, payload)
            runner = make_runner(
                session_id=session["id"],
                request=payload,
                device=device,
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=adapter,
                event_bus=event_bus,
                reports=reports,
            )

            task = asyncio.create_task(runner.run())
            await asyncio.wait_for(runner.finished_event.wait(), timeout=5)
            await task

            detail = manager.get_session_detail(session["id"])
            event_types = [event["event_type"] for event in db.list_metric_stream_events(session["id"])]

            self.assertGreaterEqual(adapter.sysmon_attempts, 2)
            self.assertNotIn("unsupported", event_types)
            self.assertIn("gap", event_types)
            self.assertNotIn("cpu_usage", detail["metrics"])
            self.assertEqual(detail["metric_states"]["cpu_usage"]["state"], "finished")
            self.assertEqual(detail["metric_gaps"]["cpu_usage"][0]["reason"], "gap")

    def test_session_detail_keeps_full_cpu_history_for_long_sessions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(cpu_core_count=1,
                device_id="TEST-DEVICE",
                name="Long Series Device",
                os_version="18.0",
            )
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=FlakySysmonAdapter(device),
                event_bus=event_bus,
                reports=reports,
            )
            session = create_test_session(db,
                CaptureRequest(
                    device_id=device.device_id,
                    app_id="com.demo.superapp",
                    groups=["cpu"],
                )
            )

            for index in range(6_200):
                add_sample(db, session["id"], "cpu_usage", index / 100, metadata={})

            detail = manager.get_session_detail(session["id"])

            self.assertEqual(len(detail["metrics"]["cpu_usage"]), 6_200)
            self.assertEqual(detail["metrics"]["cpu_usage"][0]["value"], 0.0)
            self.assertEqual(detail["metrics"]["cpu_usage"][-1]["value"], 61.99)

    def test_session_detail_derives_sysmon_retry_gap_from_stream_events(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(cpu_core_count=1, device_id="TEST-DEVICE", name="Gap Device", os_version="18.0")
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=FlakySysmonAdapter(device),
                event_bus=event_bus,
                reports=reports,
            )
            session = create_test_session(db,
                CaptureRequest(
                    device_id=device.device_id,
                    app_id="com.demo.superapp",
                    groups=["cpu", "memory"],
                )
            )
            db.update_session_status(session["id"], status="running", started_at="2026-05-21T00:00:00+00:00")
            add_sample(db, session["id"], "cpu_usage", 0.0, metadata={})
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", ts="2026-05-21T00:00:01+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "gap", ts="2026-05-21T00:00:03+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", {"attempt": 1}, ts="2026-05-21T00:00:04+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", ts="2026-05-21T00:00:05+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "collecting", ts="2026-05-21T00:00:06+00:00")
            add_sample(db, session["id"], "cpu_usage", 25.0, metadata={})

            detail = manager.get_session_detail(session["id"])

            self.assertEqual(detail["summary"]["cpu_usage"]["min"], 0.0)
            self.assertEqual(detail["metric_states"]["cpu_usage"]["state"], "collecting")
            self.assertEqual(detail["metric_states"]["cpu_usage"]["stream_name"], "cpu_usage")
            self.assertEqual(
                detail["metric_gaps"]["cpu_usage"],
                [
                    {
                        "start_ts": "2026-05-21T00:00:03+00:00",
                        "end_ts": "2026-05-21T00:00:06+00:00",
                        "stream_name": "cpu_usage",
                        "reason": "gap",
                        "message": None,
                    }
                ],
            )

    def test_session_detail_reports_failed_waiting_sysmon_without_fake_metrics(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            event_bus = EventBus()
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            device = DeviceInfo(cpu_core_count=1, device_id="TEST-DEVICE", name="Failed Device", os_version="18.0")
            manager = SessionManager(
                settings=settings,
                db=db,
                adapter=FlakySysmonAdapter(device),
                event_bus=event_bus,
                reports=reports,
            )
            session = create_test_session(db,
                CaptureRequest(
                    device_id=device.device_id,
                    app_id="com.demo.superapp",
                    groups=["cpu", "memory"],
                )
            )
            db.update_session_status(session["id"], status="running", started_at="2026-05-21T00:00:00+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", ts="2026-05-21T00:00:01+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", {"attempt": 3}, ts="2026-05-21T00:00:02+00:00")
            db.add_metric_stream_event(
                session["id"],
                "cpu_usage",
                "unsupported",
                {"message": "retry limit exceeded"},
                ts="2026-05-21T00:00:03+00:00",
            )

            detail = manager.get_session_detail(session["id"])

            self.assertNotIn("cpu_usage", detail["metrics"])
            self.assertEqual(detail["metric_states"]["cpu_usage"]["state"], "failed")
            self.assertIsNone(detail["metric_states"]["cpu_usage"]["first_sample_ts"])
            self.assertEqual(detail["metric_states"]["cpu_usage"]["message"], "retry limit exceeded")
            self.assertEqual(detail["metric_gaps"]["cpu_usage"][0]["reason"], "unsupported")

    def test_report_chart_does_not_pad_leading_gap_with_zero(self):
        reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")

        chart = reports._chart(
            [
                {"ts": "2026-01-01T00:00:04+00:00", "elapsed_sec": 4, "value": 100.0},
                {"ts": "2026-01-01T00:00:08+00:00", "elapsed_sec": 8, "value": 200.0},
            ],
            {
                "started_at": "2026-01-01T00:00:00+00:00",
                "ended_at": "2026-01-01T00:00:10+00:00",
            },
            "MB",
        )

        self.assertTrue(chart["has_data"])
        self.assertEqual(len(str(chart["polyline"]).split()), 2)
        self.assertEqual(chart["min_text"], "100MB")
        self.assertEqual(chart["max_text"], "200MB")

    def test_report_payload_keeps_full_history_and_gap_metadata_inline(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            settings = Settings.from_env(root)
            db = Database(settings.db_path)
            reports = ReportRenderer(Path(__file__).resolve().parents[1] / "src" / "canary" / "templates")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="TEST-DEVICE",
                    app_id="com.demo.superapp",
                    groups=["cpu"],
                )
            )
            db.update_session_status(
                session["id"],
                status="finished",
                started_at="2026-05-21T00:00:00+00:00",
                ended_at="2026-05-21T02:00:00+00:00",
            )
            for index in range(6_200):
                add_sample(db, session["id"], "cpu_usage", index / 100, metadata={})
            db.add_metric_stream_event(session["id"], "cpu_usage", "starting", ts="2026-05-21T00:00:01+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "gap", ts="2026-05-21T00:20:00+00:00")
            db.add_metric_stream_event(session["id"], "cpu_usage", "collecting", ts="2026-05-21T00:21:00+00:00")

            context = reports.build_session_report_context(db, session["id"])
            html = reports.render_session_report_html(db, session["id"])
            cpu_item = next(item for item in context["report_metrics"] if item["metric_name"] == "cpu_usage")

            self.assertEqual(len(cpu_item["chart_payload"]["points"]), 6_200)
            self.assertEqual(cpu_item["chart_payload"]["points"][0]["value"], 0.0)
            self.assertEqual(cpu_item["chart_payload"]["gaps"][0]["reason"], "gap")
            self.assertIn("echarts.init", html)
            import json, re
            payload = json.loads(re.search(r'class="report-chart-payload"[^>]*>(.*?)</script>', html, re.S)[1])
            self.assertEqual(len(payload['points']), 6200)
            self.assertIn('ts', payload['points'][0])
            self.assertNotIn('<script src="https://', html)
            self.assertNotIn('<script src="http://', html)
