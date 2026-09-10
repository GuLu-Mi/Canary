import asyncio
import tempfile
import unittest
from pathlib import Path

from canary.adapters.base import AdapterError
from canary.adapters.mock import MockAdapter
from canary.chart_metadata import build_metric_chart_metadata
from canary.db import Database
from canary.event_bus import EventBus
from canary.reporting import ReportRenderer
from canary.schemas import DeviceInfo, SessionCreateRequest
from canary.session_runner import SessionRunner
from canary.settings import Settings


class BatteryTemperatureTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.settings = Settings.from_env(Path(self.temp_dir.name))
        self.db = Database(self.settings.db_path)
        self.request = SessionCreateRequest(device_udid="battery-device", metrics=["battery"])
        self.session = self.db.create_session(self.request)
        self.device = DeviceInfo(udid="battery-device", name="Battery test device")
        self.runner = SessionRunner(
            session_id=self.session["id"],
            request=self.request,
            device=self.device,
            settings=self.settings,
            db=self.db,
            adapter=MockAdapter(),
            event_bus=EventBus(),
            reports=ReportRenderer(Path(__file__).resolve().parents[1] / "src/canary/templates"),
        )

    async def collect_snapshots(self, snapshots):
        remaining = iter(snapshots)

        async def read_snapshot(device):
            self.assertEqual(device.udid, "battery-device")
            item = next(remaining)
            if item is snapshots[-1]:
                self.runner.stop_event.set()
            if isinstance(item, Exception):
                raise item
            return item

        # The external device read is replaced; persistence, events and conversion remain real.
        self.runner.adapter.get_battery_snapshot = read_snapshot
        await asyncio.wait_for(self.runner._battery_loop(), timeout=8)

    def metadata(self):
        return build_metric_chart_metadata(
            {"metrics": ["battery"], "status": "running"},
            self.db.metric_series(self.session["id"]),
            self.db.list_metric_stream_events(self.session["id"]),
        )

    async def test_missing_temperature_reports_unavailable_without_null_or_boot_history_samples(self):
        missing = {
            "BatteryData": {"CurrentCapacity": 75, "BatteryPower": 1200},
            "DeadBatteryBootData": {"GeneralPayload": {"AverageBattSkinTemp": 0}},
        }
        await self.collect_snapshots([missing, dict(missing)])

        self.assertEqual(self.db.list_metrics(self.session["id"]), [])
        logs = self.db.list_logs(self.session["id"])
        self.assertEqual(len(logs), 1)
        self.assertIn("Temperature", logs[0]["message"])
        self.assertEqual(logs[0]["payload"]["metric_name"], "battery_temp_c")
        gaps, states = self.metadata()
        self.assertEqual(states["battery_temp_c"]["state"], "unavailable")
        self.assertEqual(states["battery_temp_c"]["stream_name"], "battery")
        self.assertIsNone(states["battery_temp_c"]["first_sample_ts"])
        self.assertEqual(gaps["battery_temp_c"], [])

    async def test_diagnostic_failure_is_logged_and_collection_recovers(self):
        await self.collect_snapshots([AdapterError("battery connection interrupted"), {"Temperature": 3520}])

        samples = self.db.list_metrics(self.session["id"])
        self.assertEqual([sample["value"] for sample in samples], [35.2])
        self.assertEqual(samples[0]["scope"], "device")
        logs = self.db.list_logs(self.session["id"])
        self.assertTrue(any(log["level"] == "ERROR" and "battery connection interrupted" in log["message"] for log in logs))
        events = self.db.list_metric_stream_events(self.session["id"])
        self.assertEqual([event["event_type"] for event in events], ["started", "failed", "recovered"])
        _, states = self.metadata()
        self.assertEqual(states["battery_temp_c"]["state"], "collecting")

    async def test_missing_temperature_can_recover_to_real_zero_reading(self):
        await self.collect_snapshots([{"CurrentCapacity": 75}, {"Temperature": 0}])

        self.assertEqual([sample["value"] for sample in self.db.list_metrics(self.session["id"])], [0.0])
        _, states = self.metadata()
        self.assertEqual(states["battery_temp_c"]["state"], "collecting")
        self.assertIsNone(states["battery_temp_c"]["message"])

    async def test_diagnostic_error_without_readings_reports_failed(self):
        await self.collect_snapshots([AdapterError("battery service unavailable")])

        self.assertEqual(self.db.list_metrics(self.session["id"]), [])
        _, states = self.metadata()
        self.assertEqual(states["battery_temp_c"]["state"], "failed")
        self.assertIn("battery service unavailable", states["battery_temp_c"]["message"])

    async def test_diagnostic_failure_after_readings_keeps_a_gap_until_recovery(self):
        await self.collect_snapshots([
            {"Temperature": 3500},
            AdapterError("battery read disconnected"),
            {"Temperature": 3510},
        ])

        gaps, states = self.metadata()
        self.assertEqual(states["battery_temp_c"]["state"], "collecting")
        self.assertEqual(len(gaps["battery_temp_c"]), 1)
        self.assertEqual(gaps["battery_temp_c"][0]["reason"], "diagnostics-error")
        self.assertIsNotNone(gaps["battery_temp_c"][0]["end_ts"])


class BatteryChartMetadataTests(unittest.TestCase):
    def test_legacy_null_temperature_samples_are_unavailable_in_running_and_finished_sessions(self):
        for status in ("running", "finished"):
            with self.subTest(status=status):
                gaps, states = build_metric_chart_metadata(
                    {"metrics": ["battery"], "status": status},
                    {"battery_temp_c": [{"ts": "2026-09-10T00:00:01+00:00", "value": None}]},
                    [],
                )
                self.assertEqual(states["battery_temp_c"]["state"], "unavailable")
                self.assertIn("实时电池温度", states["battery_temp_c"]["message"])
                self.assertIsNone(states["battery_temp_c"]["first_sample_ts"])
                self.assertIsNone(states["battery_temp_c"]["last_sample_ts"])
                self.assertEqual(gaps["battery_temp_c"], [])

    def test_selected_temperature_stays_waiting_until_diagnostics_replies(self):
        _, states = build_metric_chart_metadata({"metrics": ["battery"], "status": "running"}, {}, [])
        self.assertEqual(states["battery_temp_c"]["state"], "waiting")

    def test_unavailable_interval_after_real_temperature_closes_on_recovery(self):
        gaps, states = build_metric_chart_metadata(
            {"metrics": ["battery"], "status": "running"},
            {"battery_temp_c": [
                {"ts": "2026-09-10T00:00:01+00:00", "value": 35.2},
                {"ts": "2026-09-10T00:00:04+00:00", "value": 35.4},
            ]},
            [
                {"stream_name": "battery", "event_type": "unavailable", "ts": "2026-09-10T00:00:02+00:00", "payload": {"message": "Temperature missing"}},
                {"stream_name": "battery", "event_type": "recovered", "ts": "2026-09-10T00:00:04+00:00", "payload": {}},
            ],
        )
        self.assertEqual(states["battery_temp_c"]["state"], "collecting")
        self.assertEqual(gaps["battery_temp_c"], [{
            "start_ts": "2026-09-10T00:00:02+00:00",
            "end_ts": "2026-09-10T00:00:04+00:00",
            "stream_name": "battery",
            "reason": "temperature-unavailable",
            "message": "Temperature missing",
        }])
