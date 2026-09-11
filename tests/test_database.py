from helpers import add_sample, create_test_session
import tempfile
import unittest
from pathlib import Path
import re
import sqlite3
import time

from canary.db import Database
from canary.schemas import DeviceInfo, CaptureRequest


class DatabaseTests(unittest.TestCase):
    def test_session_display_names_are_snapshots_and_custom_titles_are_preserved(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "test.sqlite3"
            db = Database(path)
            for title in (None, "   ", "冷启动验证"):
                with self.subTest(title=title):
                    session = create_test_session(db,
                        CaptureRequest(groups=["cpu", "memory", "energy"], device_id="device-1", app_id="com.demo.video", session_name=title),
                        app_name="抖音",
                        device_name="测试 iPhone",
                    )
                    db.upsert_devices([DeviceInfo(device_id="device-1", name="已改名 iPhone")])
                    stored = Database(path).get_session(session["id"])
                    self.assertEqual(stored["app_name"], "抖音")
                    self.assertEqual(stored["device_name"], "测试 iPhone")
                    self.assertEqual(stored["app_id"], "com.demo.video")
                    self.assertEqual(stored["device_id"], "device-1")
                    if title and title.strip():
                        self.assertEqual(stored["session_name"], title)
                    else:
                        self.assertRegex(stored["session_name"], r"^抖音 @ \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")

    def test_new_database_reopens_without_losing_name_snapshots(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "test.sqlite3"
            db = Database(path)
            db.upsert_devices([DeviceInfo(device_id="device-1", name="测试 iPhone")])
            session = create_test_session(db,
                CaptureRequest(groups=["cpu", "memory", "energy"], device_id="device-1", app_id="com.demo.video", session_name="原有记录"), app_name="抖音", device_name="测试 iPhone"
            )
            other = create_test_session(db, CaptureRequest(groups=["cpu", "memory", "energy"], device_id="device-2", app_id="com.demo.video"))
            add_sample(db, session["id"], "cpu_usage", 12.0, metadata={})
            db.flush()
            reopened = Database(path)
            reopened.init_schema()  # Startup is repeatable.
            restored = reopened.get_session(session["id"])
            self.assertEqual(restored["session_name"], "原有记录")
            self.assertEqual(restored["device_name"], "测试 iPhone")
            self.assertEqual(restored["app_name"], "抖音")
            self.assertEqual(restored["sample_count"], 1)
            self.assertIsNone(reopened.get_session(other["id"])["app_name"])

    def test_session_lifecycle_and_summary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.superapp",
                    groups=["cpu", "memory"],
                )
            )
            db.update_session_status(session["id"], status="running", started_at="2026-01-01T00:00:00+00:00")
            add_sample(db, session["id"], "cpu_usage", 11.2, metadata={"pid": 123})
            add_sample(db, session["id"], "cpu_usage", 25.7, metadata={"pid": 123})
            add_sample(db, session["id"], "phys_footprint_mb", 512.0, metadata={"pid": 123})
            db.add_log(session["id"], "platform", "INFO", "hello")
            db.add_alert(session["id"], "warning", "cpu_usage", "too high")

            summary = db.metric_summary(session["id"])
            detail = db.get_session(session["id"])

            self.assertEqual(detail["status"], "running")
            self.assertRegex(session["session_name"], r"^com\.demo\.superapp @ \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
            self.assertEqual(detail["started_at"], "2026-01-01T00:00:00+00:00")
            self.assertAlmostEqual(summary["cpu_usage"]["max"], 25.7)
            self.assertAlmostEqual(summary["cpu_usage"]["avg"], 18.45)
            self.assertEqual(len(db.list_logs(session["id"])), 1)
            self.assertEqual(len(db.list_alerts(session["id"])), 1)

    def test_metric_series_keeps_full_app_energy_history(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.superapp",
                    groups=["cpu", "energy"],
                )
            )

            for value in (1.0, 2.0, 3.0, 4.0):
                add_sample(db, session["id"], "app_energy_impact", value)
            for value in (10.0, 20.0, 30.0, 40.0):
                add_sample(db, session["id"], "cpu_usage", value, metadata={})

            series = db.metric_series(session["id"], limit_per_metric=2)

            self.assertEqual([point["value"] for point in series["app_energy_impact"]], [1.0, 2.0, 3.0, 4.0])
            self.assertEqual([point["value"] for point in series["cpu_usage"]], [30.0, 40.0])

    def test_metric_series_defaults_to_full_non_energy_history_in_chronological_order(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.superapp",
                    groups=["cpu"],
                )
            )

            for index in range(6_200):
                add_sample(db, session["id"], "cpu_usage", index / 100, metadata={})

            series = db.metric_series(session["id"], slim=True)
            summary = db.metric_summary(session["id"])

            self.assertEqual(len(series["cpu_usage"]), 6_200)
            self.assertEqual(series["cpu_usage"][0]["value"], 0.0)
            self.assertEqual(series["cpu_usage"][-1]["value"], 61.99)
            self.assertEqual(summary["cpu_usage"]["count"], 6_200)
            self.assertEqual(summary["cpu_usage"]["min"], 0.0)

    def test_metric_stream_events_round_trip_payload(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "events.sqlite3"
            db = Database(db_path)
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.superapp",
                    groups=["cpu"],
                )
            )

            db.add_metric_stream_event(
                session["id"],
                "cpu_usage",
                "starting",
                {"generation": 1},
                ts="2026-05-21T00:00:01+00:00",
            )
            db.add_metric_stream_event(
                session["id"],
                "cpu_usage",
                "gap",
                {"attempt": 1},
                ts="2026-05-21T00:00:02+00:00",
            )

            events = db.list_metric_stream_events(session["id"])

            self.assertEqual([event["event_type"] for event in events], ["starting", "gap"])
            self.assertEqual([event["ts"] for event in events], ["2026-05-21T00:00:01+00:00", "2026-05-21T00:00:02+00:00"])
            self.assertEqual(events[1]["payload"], {"attempt": 1})

    def test_upsert_devices_keeps_latest_values_and_cpu_core_count(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")

            db.upsert_devices(
                [
                    DeviceInfo(
                        device_id="device-1",
                        name="iPhone 15",
                        os_version="17.4",
                        cpu_core_count=6,
                        raw={"stage": 1},
                    )
                ]
            )
            db.upsert_devices(
                [
                    DeviceInfo(
                        device_id="device-1",
                        name="iPhone 15 Pro",
                        os_version="17.5",
                        cpu_core_count=None,
                        raw={"stage": 2},
                    )
                ]
            )

            devices = db.list_known_devices()
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0]["name"], "iPhone 15 Pro")
            self.assertEqual(devices[0]["os_version"], "17.5")
            self.assertEqual(devices[0]["cpu_core_count"], 6)

    def test_upsert_devices_backfills_cpu_core_count_to_memory_object(self):
        """验证 upsert 时如果内存对象 cpu_core_count=None 但数据库有值，会回填到对象上。"""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")

            # 第一次写入：带 cpu_core_count=6
            db.upsert_devices(
                [DeviceInfo(device_id="device-1", name="iPhone 15", cpu_core_count=6, raw={})]
            )

            # 第二次写入：cpu_core_count=None（模拟 adapter.list_devices() 的行为）
            device = DeviceInfo(device_id="device-1", name="iPhone 15", cpu_core_count=None, raw={})
            db.upsert_devices([device])

            # 验证：内存对象被回填为 6
            self.assertEqual(device.cpu_core_count, 6)

            # 验证：数据库中的值也仍然是 6
            devices = db.list_known_devices()
            self.assertEqual(devices[0]["cpu_core_count"], 6)

    def test_upsert_devices_no_backfill_when_core_count_already_set(self):
        """验证当内存对象已有 cpu_core_count 时不会被数据库旧值覆盖。"""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")

            db.upsert_devices(
                [DeviceInfo(device_id="device-1", name="iPhone 15", cpu_core_count=6, raw={})]
            )

            # 第二次写入：带新的 cpu_core_count=8（比如设备换了）
            device = DeviceInfo(device_id="device-1", name="iPhone 15", cpu_core_count=8, raw={})
            db.upsert_devices([device])

            # 验证：内存对象保持为 8，不会被旧值 6 覆盖
            self.assertEqual(device.cpu_core_count, 8)

            # 验证：数据库中也更新为 8
            devices = db.list_known_devices()
            self.assertEqual(devices[0]["cpu_core_count"], 8)

    def test_upsert_devices_new_device_no_backfill(self):
        """验证全新设备（INSERT 分支）不会触发回填逻辑。"""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")

            device = DeviceInfo(device_id="device-new", name="iPhone 16", cpu_core_count=None, raw={})
            db.upsert_devices([device])

            # 全新设备，数据库也没有值，内存对象应该仍为 None
            self.assertIsNone(device.cpu_core_count)

    def test_delete_session_removes_all_data(self):
        """Create a session with metrics and alerts, delete it, verify everything is gone."""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.app",
                    groups=["cpu"],
                )
            )
            sid = session["id"]
            add_sample(db, sid, "cpu_usage", 10.0, metadata={})
            add_sample(db, sid, "cpu_usage", 20.0, metadata={})
            db.add_log(sid, "platform", "INFO", "hello")
            db.add_alert(sid, "warning", "cpu_usage", "too high")

            # Verify data exists before deletion
            self.assertIsNotNone(db.get_session(sid))
            self.assertEqual(len(db.list_metrics(sid)), 2)
            self.assertEqual(len(db.list_logs(sid)), 1)
            self.assertEqual(len(db.list_alerts(sid)), 1)

            # Delete and verify everything is gone
            result = db.delete_session(sid)
            self.assertTrue(result)
            self.assertIsNone(db.get_session(sid))
            self.assertEqual(len(db.list_metrics(sid)), 0)
            self.assertEqual(len(db.list_logs(sid)), 0)
            self.assertEqual(len(db.list_alerts(sid)), 0)

    def test_list_sessions_with_limit(self):
        """Create 3 sessions, list with limit=2, verify only 2 returned."""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            for i in range(3):
                create_test_session(db,
                    CaptureRequest(
                        device_id=f"device-{i}",
                        app_id=f"com.demo.app{i}",
                        groups=["cpu"],
                    )
                )

            sessions = db.list_sessions(limit=2)
            self.assertEqual(len(sessions), 2)

            sessions_all = db.list_sessions(limit=None)
            self.assertEqual(len(sessions_all), 3)

    def test_count_metrics_returns_correct_count(self):
        """Insert metrics, verify count_metrics returns correct number."""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.app",
                    groups=["cpu", "memory"],
                )
            )
            sid = session["id"]

            self.assertEqual(db.count_metrics(sid), 0)

            add_sample(db, sid, "cpu_usage", 10.0, metadata={})
            add_sample(db, sid, "cpu_usage", 20.0, metadata={})
            add_sample(db, sid, "phys_footprint_mb", 256.0, metadata={})

            self.assertEqual(db.count_metrics(sid), 3)

    def test_list_metrics_with_offset(self):
        """Insert metrics, verify offset/limit works."""
        with tempfile.TemporaryDirectory() as temp_dir:
            db = Database(Path(temp_dir) / "test.sqlite3")
            session = create_test_session(db,
                CaptureRequest(
                    device_id="mock-device",
                    app_id="com.demo.app",
                    groups=["cpu"],
                )
            )
            sid = session["id"]

            for i in range(5):
                add_sample(db, sid, "cpu_usage", float(i * 10), metadata={})

            # Get all
            all_metrics = db.list_metrics(sid)
            self.assertEqual(len(all_metrics), 5)

            # Get first 2
            first_two = db.list_metrics(sid, limit=2)
            self.assertEqual(len(first_two), 2)
            self.assertAlmostEqual(first_two[0]["value"], 0.0)
            self.assertAlmostEqual(first_two[1]["value"], 10.0)

            # Get with offset
            offset_two = db.list_metrics(sid, limit=2, offset=2)
            self.assertEqual(len(offset_two), 2)
            self.assertAlmostEqual(offset_two[0]["value"], 20.0)
            self.assertAlmostEqual(offset_two[1]["value"], 30.0)
