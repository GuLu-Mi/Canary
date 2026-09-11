import json
import re
import os
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.settings import Settings
from helpers import make_test_client, wait_for_condition


class ApiTests(unittest.TestCase):
    def test_removed_battery_metric_is_rejected_without_creating_a_session(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client, _ = make_test_client(Path(temp_dir))
            with client:
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_id": "MOCK-00008140",
                        "app_id": "com.demo.shopping",
                        "groups": ["battery"],
                        "duration_sec": 1,
                    },
                )
                self.assertEqual(response.status_code, 422)
                self.assertEqual(client.get("/api/sessions").json(), [])

    def test_default_session_collects_only_cpu_memory_and_app_energy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client, _ = make_test_client(Path(temp_dir))
            with client:
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": "MOCK-00008140",
                        "app_id": "com.demo.shopping",
                        "groups": ["cpu", "memory", "energy"],
                        "duration_sec": 1,
                    },
                )
                self.assertEqual(created.status_code, 200)
                session = created.json()
                self.assertEqual(session["metrics"], ["cpu", "memory", "energy"])
                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{session['id']}").json()["session"]["status"] == "finished",
                )
                detail = client.get(f"/api/sessions/{session['id']}").json()
                expected_metrics = {"cpu_usage", "phys_footprint_mb", "resident_size_mb", "app_energy_impact"}
                self.assertEqual(set(detail["metrics"]), expected_metrics)
                self.assertEqual(set(detail["metric_states"]), expected_metrics)

    def test_energy_only_session_collects_and_advertises_only_app_energy(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client, _ = make_test_client(Path(temp_dir))
            with client:
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": "MOCK-00008140",
                        "app_id": "com.demo.shopping",
                        "groups": ["energy"],
                        "duration_sec": 1,
                    },
                )
                self.assertEqual(created.status_code, 200)
                session_id = created.json()["id"]
                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{session_id}").json()["session"]["status"] == "finished",
                )
                detail = client.get(f"/api/sessions/{session_id}").json()
                self.assertEqual(set(detail["metrics"]), {"app_energy_impact"})
                self.assertEqual(set(detail["metric_states"]), {"app_energy_impact"})

    def test_direct_session_creation_resolves_names_without_opening_app_picker(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            client, _ = make_test_client(Path(temp_dir))
            with client:
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": "MOCK-00008140",
                        "app_id": "com.demo.shopping",
                        "session_name": "自定义回归测试",
                        "groups": ["cpu"],
                        "duration_sec": 1,
                    },
                )
                self.assertEqual(created.status_code, 200)
                session = created.json()
                self.assertEqual(session["session_name"], "自定义回归测试")
                self.assertEqual(session["app_name"], "Demo Shop")
                self.assertEqual(session["device_name"], "Mock iPhone 16 Pro")
                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{session['id']}").json()["session"]["status"] == "finished",
                )
                report = client.get(f"/reports/{session['id']}")
                self.assertIn("<dd>Demo Shop</dd>", report.text)
                self.assertTrue("<dd>Mock iPhone 16 Pro · iOS" in report.text)

    def test_mock_session_flow(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                devices = client.get("/api/devices").json()["devices"]
                self.assertTrue(devices)

                apps = client.get(f"/api/devices/{devices[0]['device_id']}/apps").json()["apps"]
                self.assertTrue(apps)

                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": devices[0]["device_id"],
                        "app_id": apps[0]["app_id"],
                        "groups": client.get("/api/bootstrap").json()["default_metrics"],
                        "duration_sec": 2,
                    },
                ).json()
                self.assertIn("id", created)
                self.assertNotIn("T", created["session_name"])
                self.assertTrue(created["session_name"].startswith(f"{apps[0]['name']} @ "))
                self.assertEqual(created["app_name"], apps[0]["name"])
                self.assertEqual(created["device_name"], devices[0]["name"])

                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{created['id']}").json()["session"]["status"] == "finished",
                    timeout=10,
                    message="Session did not finish in time",
                )
                detail = client.get(f"/api/sessions/{created['id']}").json()
                expected_metrics = {
                    "cpu_usage", "phys_footprint_mb", "resident_size_mb",
                    "app_fps", "app_network_kbps", "app_energy_impact",
                }
                self.assertEqual(set(detail["metrics"]), expected_metrics)
                self.assertEqual(set(detail["metric_states"]), expected_metrics)
                self.assertIn(detail["session"]["status"], {"finished", "running", "stopping"})
                self.assertIn("app_energy_impact", detail["summary"])
                self.assertIn("app_energy_impact", detail["metrics"])
                energy_values = [float(point["value"]) for point in detail["metrics"]["app_energy_impact"] if point.get("value") is not None]
                self.assertTrue(energy_values)
                self.assertEqual(energy_values, sorted(energy_values))
                self.assertNotIn("virtual_size_mb", detail["summary"])
                self.assertNotIn("virtual_size_mb", detail["metrics"])

                report = client.get(f"/reports/{created['id']}")
                self.assertEqual(report.status_code, 200)
                self.assertIn("CPU 使用率", report.text)
                self.assertIn("应用累计耗电", report.text)
                chart_payloads = re.findall(
                    r'<script type="application/json" class="report-chart-payload"[^>]*>(.*?)</script>',
                    report.text,
                    flags=re.S,
                )
                self.assertTrue(chart_payloads)
                chart = json.loads(chart_payloads[0])
                self.assertTrue(chart["started_at"])
                self.assertTrue(chart["ended_at"])
                self.assertTrue(chart["points"])
                self.assertIn("min", report.text)
                self.assertIn("max", report.text)
                self.assertIn("采样点", report.text)
                self.assertIn("网络", report.text)
                self.assertNotIn("kKB/s", report.text)
                self.assertNotIn("虚拟内存", report.text)
                self.assertNotIn("工件", report.text)

                index_page = client.get("/")
                self.assertEqual(index_page.status_code, 200)
                self.assertIn('<div id="root"', index_page.text)
                self.assertNotIn("截图", index_page.text)
                self.assertNotIn("拉取 Crash", index_page.text)
                self.assertNotIn("工件", index_page.text)

                reports_page = client.get("/reports")
                self.assertEqual(reports_page.status_code, 200)
                self.assertIn('<div id="root"', reports_page.text)

                sessions = client.get("/api/sessions").json()
                self.assertIn(created["session_name"], [session["session_name"] for session in sessions])

                report_sessions = client.get("/api/reports/sessions").json()
                self.assertIn(created["session_name"], [session["session_name"] for session in report_sessions])
                self.assertEqual(report_sessions[0]["app_name"], apps[0]["name"])
                self.assertEqual(report_sessions[0]["device_name"], devices[0]["name"])

    def test_delete_session_removes_report_entries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "session_name": "删除验证会话",
                        "groups": ["cpu"],
                        "duration_sec": 1,
                    },
                ).json()

                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{created['id']}").json()["session"]["status"] == "finished",
                    timeout=10,
                    message="Session did not finish in time",
                )

                deleted = client.delete(f"/api/sessions/{created['id']}")
                self.assertEqual(deleted.status_code, 200)
                self.assertTrue(deleted.json()["deleted"])

                sessions = client.get("/api/sessions").json()
                self.assertNotIn(created["id"], [session["id"] for session in sessions])

                report = client.get(f"/reports/{created['id']}")
                self.assertEqual(report.status_code, 404)

                reports_page = client.get("/reports")
                self.assertEqual(reports_page.status_code, 200)
                self.assertNotIn("删除验证会话", reports_page.text)

    def test_process_bound_metric_requires_app_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "groups": ["energy"],
                    },
                )
                self.assertEqual(response.status_code, 422)
                self.assertEqual(
                    response.json()["detail"][0]["loc"],
                    ["body", "app_id"],
                )

    def test_negative_thresholds_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "groups": ["cpu"],
                        "thresholds": {"cpu_usage": -1},
                    },
                )
                self.assertEqual(response.status_code, 422)
                self.assertEqual(response.json()["detail"][0]["loc"], ["body", "thresholds"])

    def test_cpu_threshold_above_100_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "groups": ["cpu"],
                        "thresholds": {"cpu_usage": 105},
                    },
                )
                self.assertEqual(response.status_code, 422)
                self.assertIn("不能大于 100", response.text)

    def test_stop_session_updates_status(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "groups": ["cpu", "memory"],
                    },
                ).json()
                stopped = client.post(f"/api/sessions/{created['id']}/stop").json()
                self.assertIn(stopped["status"], {"stopping", "finished"})

                detail = client.get(f"/api/sessions/{created['id']}").json()
                self.assertFalse(detail["live"])

    def test_session_without_client_activity_auto_stops(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            os.environ["CANARY_SESSION_CLIENT_TIMEOUT_SEC"] = "2"
            os.environ["CANARY_SESSION_CLIENT_CHECK_SEC"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "groups": ["cpu"],
                    },
                ).json()

                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{created['id']}").json()["session"]["status"] == "finished",
                    timeout=10,
                    message="Session did not auto-stop due to client timeout",
                )

                detail = client.get(f"/api/sessions/{created['id']}").json()
                self.assertFalse(detail["live"])
                self.assertEqual(detail["session"]["status"], "finished")
                self.assertTrue(
                    any("心跳超时" in log["message"] for log in detail["logs"]),
                    "expected auto-stop warning log when client activity times out",
                )

    def test_session_heartbeat_endpoint_keeps_session_alive(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            os.environ["CANARY_SESSION_CLIENT_TIMEOUT_SEC"] = "2"
            os.environ["CANARY_SESSION_CLIENT_CHECK_SEC"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()["devices"][0]
                app_info = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_id": device["device_id"],
                        "app_id": app_info["app_id"],
                        "groups": ["cpu"],
                    },
                ).json()

                # Intentional delay: let the auto-stop checker tick at least once
                # before sending heartbeat to verify it resets the timeout.
                time.sleep(1)
                heartbeat = client.post(f"/api/sessions/{created['id']}/heartbeat")
                self.assertEqual(heartbeat.status_code, 200)
                self.assertTrue(heartbeat.json()["live"])

                # Intentional delay: total elapsed > client_timeout (2s) to prove
                # the heartbeat successfully extended the session's lifetime.
                time.sleep(1.2)

                detail = client.get(f"/api/sessions/{created['id']}").json()
                self.assertTrue(detail["live"])
                self.assertIn(detail["session"]["status"], {"running", "starting"})

                client.post(f"/api/sessions/{created['id']}/stop")
                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{created['id']}").json()["session"]["status"] == "finished",
                    timeout=5,
                    message="Session did not finish after stop",
                )
