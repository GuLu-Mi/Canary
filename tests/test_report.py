from helpers import add_sample, create_test_session
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from canary.db import Database
from canary.reporting import ReportRenderer
from canary.schemas import CaptureRequest


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db = Database(Path(self.temp_dir.name) / "report.sqlite3")
        self.renderer = ReportRenderer(Path(__file__).parents[1] / "src/canary/templates")
        self.session = create_test_session(self.db, CaptureRequest(
            device_id="sample-device",
            app_id="com.example.app",
            session_name="Report <sample>",
            groups=["cpu", "memory", "energy"],
        ))
        self.session_id = self.session["id"]
        self.db.update_session_status(
            self.session_id,
            status="finished",
            started_at="2026-09-10T00:00:00+00:00",
            ended_at="2026-09-10T00:01:00+00:00",
        )

    def render(self):
        return self.renderer.render_session_report_html(self.db, self.session_id)

    def test_report_exposes_labeled_appearance_choices_and_session_identity(self):
        html = re.sub(r"<script\b.*?</script>", "", self.render(), flags=re.S)
        self.assertIn('for="report-palette"', html)
        select = re.search(r'<select[^>]*id="report-palette"[^>]*>(.*?)</select>', html, re.S)
        self.assertIsNotNone(select)
        self.assertEqual(
            re.findall(r'<option value="([^"]+)"', select.group(1)),
            ["white", "ivory", "sage", "mist", "graphite", "system"],
        )
        self.assertIn("Report &lt;sample&gt;", html)
        self.assertIn("sample-device", html)
        self.assertIn("com.example.app", html)
        self.assertIn("2026-09-10 08:00:00", html)

    def test_report_explains_collection_failure_without_samples(self):
        self.db.add_metric_stream_event(
            self.session_id, "cpu_usage", "unsupported", ts="2026-09-10T00:00:10+00:00",
            payload={"message": "应用性能数据读取失败"},
        )
        html = re.sub(r"<script\b.*?</script>", "", self.render(), flags=re.S)
        self.assertIn("CPU 使用率", html)
        self.assertIn("应用性能数据读取失败", html)

    def test_event_summary_keeps_alert_count_visible_and_shows_failure_reason(self):
        self.db.add_alert(self.session_id, "warning", "cpu_usage", "CPU above threshold")
        self.db.add_log(self.session_id, "platform", "ERROR", "Stream interrupted")
        self.db.update_session_status(self.session_id, status="error", error_message="Device disconnected")
        html = re.sub(r"<script\b.*?</script>", "", self.render(), flags=re.S)
        summary = re.search(r'<summary[^>]*id="report-events-heading"[^>]*>(.*?)</summary>', html, re.S)
        self.assertIsNotNone(summary)
        self.assertIn("1 条告警", summary.group(1))
        self.assertIn("Device disconnected", html)
        self.assertIn("CPU above threshold", html)
        self.assertIn("Stream interrupted", html)

    def test_offline_payload_preserves_cumulative_energy_timestamps_and_gaps(self):
        for second, value in [(0, 1), (30, 6), (60, 9)]:
            timestamp = f"2026-09-10T00:{second // 60:02d}:{second % 60:02d}+00:00"
            add_sample(self.db, self.session_id, "app_energy_impact", value, ts=timestamp, elapsed_sec=second)
        self.db.add_metric_stream_event(
            self.session_id, "app_energy_impact", "gap", ts="2026-09-10T00:00:10+00:00",
        )
        self.db.add_metric_stream_event(
            self.session_id, "app_energy_impact", "collecting", ts="2026-09-10T00:00:20+00:00",
        )
        html = self.render()
        payloads = re.findall(
            r'<script type="application/json" class="report-chart-payload"[^>]*>(.*?)</script>', html, re.S,
        )
        energy = next(json.loads(payload) for payload in payloads if json.loads(payload)["unit"] == "分")
        self.assertEqual([point["value"] for point in energy["points"]], [1, 6, 9])
        self.assertEqual(energy["started_at"], "2026-09-10T00:00:00+00:00")
        self.assertEqual(energy["ended_at"], "2026-09-10T00:01:00+00:00")
        self.assertEqual(energy["gaps"][0]["start_ts"], "2026-09-10T00:00:10+00:00")
        self.assertEqual(energy["gaps"][0]["end_ts"], "2026-09-10T00:00:20+00:00")
        self.assertIn("累计总量", html)
        self.assertIn("9.0分", html)
        self.assertNotIn("5.3分", html)
        self.assertNotRegex(html, r'<(?:script|link)[^>]+(?:src|href)=')
        self.assertTrue(
            self.renderer.echarts_runtime_path.read_text(encoding="utf-8") in html,
            "The standalone report must embed the complete ECharts runtime",
        )

    @unittest.skipUnless(os.environ.get("CANARY_TEST_REPORT_BROWSER") == "1", "Opt-in browser/PDF check; requires frontend Playwright and Chromium")
    def test_browser_report_keeps_exact_duration_independent_zoom_and_print_bounds(self):
        """Run with CANARY_TEST_REPORT_BROWSER=1 to exercise the generated offline document."""
        self.db.update_session_status(
            self.session_id, status="finished",
            started_at="2026-09-10T10:43:10+00:00", ended_at="2026-09-10T10:46:20+00:00",
        )
        # The last sample arrives after the session ends and must not extend the axis.
        for elapsed, timestamp, value in [
            (0, "2026-09-10T10:43:10+00:00", 10),
            (90, "2026-09-10T10:44:40+00:00", 20),
            (190, "2026-09-10T10:46:20+00:00", 30),
            (196, "2026-09-10T10:46:26+00:00", 40),
        ]:
            add_sample(self.db, self.session_id, "cpu_usage", value, ts=timestamp, elapsed_sec=elapsed)
            add_sample(self.db, self.session_id, "phys_footprint_mb", value * 10, ts=timestamp, elapsed_sec=elapsed)
        report = Path(self.temp_dir.name) / "report.html"
        report.write_text(self.render(), encoding="utf-8")
        result = subprocess.run(
            ["node", str(Path(__file__).with_name("report_browser_check.cjs")), str(report)],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
