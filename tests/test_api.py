import os
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.settings import Settings
from helpers import wait_for_condition


class ApiTests(unittest.TestCase):
    def test_mock_session_flow(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                devices = client.get("/api/devices").json()
                self.assertTrue(devices)

                apps = client.get(f"/api/devices/{devices[0]['udid']}/apps").json()
                self.assertTrue(apps)

                created = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": devices[0]["udid"],
                        "bundle_id": apps[0]["bundle_id"],
                        "metrics": ["cpu", "memory", "battery", "network"],
                        "duration_sec": 2,
                    },
                ).json()
                self.assertIn("id", created)
                self.assertNotIn("T", created["session_name"])

                wait_for_condition(
                    lambda: client.get(f"/api/sessions/{created['id']}").json()["session"]["status"] == "finished",
                    timeout=10,
                    message="Session did not finish in time",
                )
                detail = client.get(f"/api/sessions/{created['id']}").json()
                self.assertTrue(detail["metrics"])
                self.assertIn(detail["session"]["status"], {"finished", "running", "stopping"})
                self.assertIn("app_energy_impact", detail["summary"])
                self.assertIn("app_energy_impact", detail["metrics"])
                energy_values = [float(point["value"]) for point in detail["metrics"]["app_energy_impact"] if point.get("value") is not None]
                self.assertTrue(energy_values)
                self.assertEqual(energy_values, sorted(energy_values))
                self.assertNotIn("battery_level", detail["summary"])
                self.assertNotIn("battery_level", detail["metrics"])
                self.assertNotIn("virtual_size_mb", detail["summary"])
                self.assertNotIn("virtual_size_mb", detail["metrics"])

                report = client.get(f"/reports/{created['id']}")
                self.assertEqual(report.status_code, 200)
                self.assertIn("CPU 使用率", report.text)
                self.assertIn("应用累计耗电", report.text)
                self.assertIn("运行时间", report.text)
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

    def test_delete_session_removes_report_entries(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "session_name": "删除验证会话",
                        "metrics": ["cpu"],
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

    def test_process_bound_metric_requires_bundle_id(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()[0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "metrics": ["battery"],
                    },
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json()["detail"],
                    "在收集 CPU、内存、网络、屏幕帧率和耗电时，需提供 bundle_id，请确保已勾选应用",
                )

    def test_negative_thresholds_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "metrics": ["cpu"],
                        "thresholds": {"cpu_usage": -1},
                    },
                )
                self.assertEqual(response.status_code, 422)
                self.assertIn("不能出现负数", response.text)

    def test_cpu_threshold_above_100_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            os.environ["CANARY_MOCK"] = "1"
            settings = Settings.from_env(root)
            app = create_app(settings)
            with TestClient(app) as client:
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                response = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "metrics": ["cpu"],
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
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "metrics": ["cpu", "memory", "battery"],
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
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "metrics": ["cpu"],
                    },
                ).json()

                wait_for_condition(
                    lambda: not client.get(f"/api/sessions/{created['id']}").json()["live"],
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
                device = client.get("/api/devices").json()[0]
                app_info = client.get(f"/api/devices/{device['udid']}/apps").json()[0]
                created = client.post(
                    "/api/sessions",
                    json={
                        "device_udid": device["udid"],
                        "bundle_id": app_info["bundle_id"],
                        "metrics": ["cpu"],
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

    def test_control_plane_accepts_uploaded_reports_and_nodes(self):
        keys = ["CANARY_MOCK", "CANARY_ROLE", "CANARY_AGENT_TOKEN"]
        original = {key: os.environ.get(key) for key in keys}
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                os.environ["CANARY_MOCK"] = "1"
                os.environ["CANARY_ROLE"] = "control"
                os.environ["CANARY_AGENT_TOKEN"] = "shared-secret"
                settings = Settings.from_env(root)
                app = create_app(settings)
                with TestClient(app) as client:
                    heartbeat = client.post(
                        "/api/collector/heartbeat",
                        headers={"X-Agent-Token": "shared-secret"},
                        json={
                            "node_id": "collector-a",
                            "node_name": "Mac mini A",
                            "host_name": "mac-mini-a.local",
                            "role": "collector",
                            "adapter_mode": "pymobiledevice3",
                            "device_count": 2,
                            "running_session_count": 1,
                            "status": "online",
                        },
                    )
                    self.assertEqual(heartbeat.status_code, 200)

                    upload = client.post(
                        "/api/collector/reports",
                        headers={"X-Agent-Token": "shared-secret"},
                        json={
                            "node": {
                                "node_id": "collector-a",
                                "node_name": "Mac mini A",
                                "host_name": "mac-mini-a.local",
                                "role": "collector",
                                "adapter_mode": "pymobiledevice3",
                                "device_count": 2,
                                "running_session_count": 0,
                                "status": "online",
                            },
                            "session": {
                                "id": "shared-session-1",
                                "session_name": "共享报告",
                                "device_udid": "UDID-1",
                                "bundle_id": "com.demo.shared",
                                "pid": 1234,
                                "status": "finished",
                                "metrics": ["cpu", "memory"],
                                "thresholds": {"cpu_usage": 80},
                                "duration_sec": 30,
                                "started_at": "2026-04-13 10:00:00",
                                "ended_at": "2026-04-13 10:00:30",
                                "error_message": None,
                                "node_id": "collector-a",
                                "node_name": "Mac mini A",
                                "sample_count": 12,
                            },
                            "detail": {
                                "summary": {
                                    "cpu_usage": {"count": 12, "min": 10.0, "max": 40.0, "avg": 24.5},
                                },
                                "metrics": {
                                    "cpu_usage": [
                                        {"ts": "2026-04-13T02:00:00+00:00", "value": 10.0, "unit": "%", "payload": {}},
                                        {"ts": "2026-04-13T02:00:05+00:00", "value": 40.0, "unit": "%", "payload": {}},
                                    ]
                                },
                                "metric_gaps": {
                                    "cpu_usage": [
                                        {
                                            "start_ts": "2026-04-13T02:00:02+00:00",
                                            "end_ts": "2026-04-13T02:00:04+00:00",
                                            "stream_name": "sysmon",
                                            "reason": "stream-interrupted",
                                            "message": None,
                                        }
                                    ]
                                },
                                "metric_states": {
                                    "cpu_usage": {
                                        "state": "finished",
                                        "stream_name": "sysmon",
                                        "first_sample_ts": "2026-04-13T02:00:00+00:00",
                                        "last_sample_ts": "2026-04-13T02:00:05+00:00",
                                        "last_event_ts": "2026-04-13T02:00:04+00:00",
                                        "message": None,
                                    }
                                },
                                "logs": [{"ts": "2026-04-13 10:00:01", "source": "platform", "level": "INFO", "message": "ok", "payload": {}}],
                                "alerts": [],
                            },
                            "report_html": "<html><body><h1>共享报告</h1></body></html>",
                        },
                    )
                    self.assertEqual(upload.status_code, 200)

                    nodes = client.get("/api/nodes")
                    self.assertEqual(nodes.status_code, 200)
                    self.assertEqual(nodes.json()[0]["node_name"], "Mac mini A")

                    sessions = client.get("/api/sessions")
                    self.assertEqual(sessions.status_code, 200)
                    self.assertEqual(sessions.json()[0]["sample_count"], 12)
                    self.assertEqual(sessions.json()[0]["node_name"], "Mac mini A")

                    detail = client.get("/api/sessions/shared-session-1")
                    self.assertEqual(detail.status_code, 200)
                    self.assertIn("cpu_usage", detail.json()["summary"])
                    self.assertEqual(detail.json()["metric_gaps"]["cpu_usage"][0]["reason"], "stream-interrupted")
                    self.assertEqual(detail.json()["metric_states"]["cpu_usage"]["stream_name"], "sysmon")

                    report = client.get("/reports/shared-session-1")
                    self.assertEqual(report.status_code, 200)
                    self.assertIn("共享报告", report.text)

                    reports_page = client.get("/reports")
                    self.assertEqual(reports_page.status_code, 200)
                    self.assertIn('<div id="root"', reports_page.text)

                    report_sessions = client.get("/api/reports/sessions")
                    self.assertEqual(report_sessions.status_code, 200)
                    self.assertIn("Mac mini A", [session["node_name"] for session in report_sessions.json()])
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
