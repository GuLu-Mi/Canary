from helpers import create_test_session
import sqlite3

import pytest

from canary.db import Database
from canary.schemas import CaptureRequest, CollectionSample, CollectionStateEvent


def test_old_database_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE sessions (id TEXT)")
    con.execute("INSERT INTO sessions VALUES ('keep')")
    con.commit()
    with pytest.raises(RuntimeError, match="数据库结构不匹配"):
        Database(path)
    assert con.execute("SELECT id FROM sessions").fetchone()[0] == "keep"
    con.close()


def test_definition_snapshot_and_exact_sample_time_round_trip(tmp_path):
    db = Database(tmp_path / "new.sqlite")
    session = create_test_session(db, CaptureRequest(device_id="dev", app_id="app", groups=["cpu"]))
    sample = CollectionSample(
        metric_id="cpu_usage", ts="2026-09-11T00:00:01+00:00", elapsed_sec=1, window_sec=1, value=12.5, source_epoch=2
    )
    db.add_collection_event(session["id"], sample)
    db.add_collection_event(
        session["id"],
        CollectionStateEvent(metric_ids=["cpu_usage"], ts=sample.ts, elapsed_sec=1, state="gap", reason="lost", source_epoch=2),
    )
    rows = db.list_metrics(session["id"])
    assert len(rows) == 1
    assert rows[0]["ts"] == sample.ts
    assert rows[0]["elapsed_sec"] == 1
    assert rows[0]["source_epoch"] == 2
    assert db.get_metric_definitions(session["id"])[0].source == "instruments.sysmon.cpu_time"
    db.delete_session(session["id"])
    assert db.get_metric_definitions(session["id"]) == []


def test_rate_summary_weights_real_windows_and_keeps_gaps(tmp_path):
    db = Database(tmp_path / "new.sqlite")
    session = create_test_session(db, CaptureRequest(device_id="dev", app_id="app", groups=["network"]))
    for elapsed, window, value in [(1, 1, 10), (4, 3, 30)]:
        db.add_collection_event(
            session["id"],
            CollectionSample(
                metric_id="app_network_kbps", ts=f"2026-09-11T00:00:0{elapsed}+00:00", elapsed_sec=elapsed, window_sec=window, value=value
            ),
        )
    assert db.metric_summary(session["id"])["app_network_kbps"]["avg"] == 25


def test_session_api_keeps_fractional_utc_bounds_and_target_snapshot(tmp_path):
    from canary.adapters.android import android_definitions
    from canary.schemas import DeviceInfo, AppInfo, CapturePlan, ProcessTarget

    db = Database(tmp_path / "new.sqlite")
    plan = CapturePlan(
        device=DeviceInfo(device_id="dev", platform="android", name="Phone", api_level=36),
        app=AppInfo(app_id="com.example.app", name="App", version="2", uid=10001, user_id=0),
        target=ProcessTarget(pid=12, starttime=99, uid=10001, process_name="com.example.app"),
        definitions=[android_definitions()["android_screen_fps"]],
        intervals_ms={"fps": 1000},
        warnings=["scope warning"],
    )
    session = db.create_session(CaptureRequest(device_id="dev", app_id=plan.app.app_id, groups=["fps"]), plan=plan)
    db.update_session_status(session["id"], status="running", started_at="2026-09-11T00:00:00.900000+00:00")
    db.update_session_status(session["id"], status="finished", ended_at="2026-09-11T00:00:02.100000+00:00")
    saved = db.get_session(session["id"])
    assert saved["started_at"] == "2026-09-11T00:00:00.900000+00:00"
    assert saved["ended_at"] == "2026-09-11T00:00:02.100000+00:00"
    assert "layer_id" not in saved["target"]
    assert saved["target"]["intervals_ms"] == plan.intervals_ms
    assert saved["target"]["app_version"] == "2"


def test_live_window_revision_replaces_sample_and_summary_without_adding_count(tmp_path):
    db = Database(tmp_path / "revisions.sqlite")
    request = CaptureRequest(device_id="dev", app_id="app", groups=["fps"])
    session = create_test_session(db, request)
    original = CollectionSample(
        metric_id="app_fps", ts="2026-09-11T00:00:01+00:00", elapsed_sec=1,
        window_sec=1, value=0, source_epoch=2, quality="partial",
    )
    db.add_collection_event(session["id"], original)
    db.add_collection_event(session["id"], original.model_copy(update={
        "ts": "2026-09-11T00:00:02+00:00", "elapsed_sec": 2, "value": 20,
        "quality": "valid",
    }))
    db.add_collection_event(session["id"], original.model_copy(update={
        "value": 60, "window_sec": 0.5, "quality": "valid",
        "metadata": {"window_revision": 1, "presented_frames": 30},
    }))

    points = db.metric_series(session["id"])["app_fps"]
    assert db.count_metrics(session["id"]) == 2
    assert [(point["elapsed_sec"], point["value"], point["window_sec"]) for point in points] == [(1, 60, 0.5), (2, 20, 1)]
    assert points[0]["quality"] == "valid"
    assert points[0]["payload"] == {"window_revision": 1, "presented_frames": 30}
    summary = db.metric_summary(session["id"])["app_fps"]
    assert summary["avg"] == pytest.approx(100 / 3)
    assert summary["valid_duration_sec"] == 1.5
    assert summary["partial_count"] == 0


@pytest.mark.parametrize("changed_identity", ["session", "epoch", "metric", "time"])
def test_live_window_revision_requires_matching_session_metric_time_and_epoch(tmp_path, changed_identity):
    db = Database(tmp_path / "revisions.sqlite")
    request = CaptureRequest(device_id="dev", app_id="app", groups=["fps", "cpu"])
    session = create_test_session(db, request)
    other = create_test_session(db, request)
    original = CollectionSample(
        metric_id="app_fps", ts="2026-09-11T00:00:01+00:00", elapsed_sec=1,
        window_sec=1, value=30, source_epoch=2,
    )
    db.add_collection_event(session["id"], original)
    changes = {"value": 60, "metadata": {"window_revision": 1}}
    target = session["id"]
    if changed_identity == "session":
        target = other["id"]
    elif changed_identity == "epoch":
        changes["source_epoch"] = 3
    elif changed_identity == "metric":
        changes["metric_id"] = "cpu_usage"
    else:
        changes["ts"] = "2026-09-11T00:00:02+00:00"

    with pytest.raises(ValueError, match="window"):
        db.add_collection_event(target, original.model_copy(update=changes))

    assert db.count_metrics(session["id"]) == 1
    assert db.metric_series(session["id"])["app_fps"][0]["value"] == 30
    assert db.count_metrics(other["id"]) == 0


@pytest.mark.parametrize("stored_revision", [1, 2])
def test_live_window_revision_ignores_repeated_and_older_versions(tmp_path, stored_revision):
    db = Database(tmp_path / "revisions.sqlite")
    request = CaptureRequest(device_id="dev", app_id="app", groups=["fps"])
    session = create_test_session(db, request)
    sample = CollectionSample(
        metric_id="app_fps", ts="2026-09-11T00:00:01+00:00", elapsed_sec=1,
        window_sec=1, value=0,
    )
    db.add_collection_event(session["id"], sample)
    db.add_collection_event(session["id"], sample.model_copy(update={
        "value": 60, "metadata": {"window_revision": stored_revision},
    }))
    db.add_collection_event(session["id"], sample.model_copy(update={
        "value": 30, "window_sec": 0.5, "quality": "partial", "metadata": {"window_revision": 1},
    }))

    points = db.metric_series(session["id"])["app_fps"]
    assert len(points) == 1
    assert points[0]["value"] == 60
    assert points[0]["window_sec"] == 1
    assert points[0]["quality"] == "valid"
    assert points[0]["payload"]["window_revision"] == stored_revision
    assert db.metric_summary(session["id"])["app_fps"]["avg"] == 60
