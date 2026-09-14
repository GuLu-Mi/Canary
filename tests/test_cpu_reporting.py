from pathlib import Path

import pytest

from canary.adapters.android import android_definitions
from canary.db import Database
from canary.event_bus import EventBus
from canary.metric_catalog import ios_definitions
from canary.reporting import ReportRenderer
from canary.schemas import AppInfo, CapturePlan, CaptureRequest, CollectionSample, CollectionStateEvent, DeviceInfo, ProcessTarget
from canary.services import SessionManager
from canary.session_runner import SessionRunner
from canary.settings import Settings


@pytest.fixture(params=["ios", "android"])
def capture(request, tmp_path):
    platform = request.param
    metric_id = "cpu_usage" if platform == "ios" else "android_cpu_usage"
    definitions = ios_definitions(["cpu"]) if platform == "ios" else [android_definitions()[metric_id]]
    settings = Settings.from_env(tmp_path)
    db = Database(settings.db_path)
    capture_request = CaptureRequest(device_id="phone", app_id="app", groups=["cpu"], thresholds={metric_id: 70})
    plan = CapturePlan(
        device=DeviceInfo(device_id="phone", name="Phone", platform=platform),
        app=AppInfo(app_id="app", name="App"),
        target=ProcessTarget(pid=123, process_name="app"),
        definitions=definitions,
    )
    session = db.create_session(capture_request, plan=plan)
    yield db, session["id"], metric_id, settings, capture_request, plan
    db._conn.close()


def sample(metric_id, value, window=1, elapsed=1, quality="valid", epoch=0):
    return CollectionSample(
        metric_id=metric_id, value=value, window_sec=window, elapsed_sec=elapsed,
        ts=f"2026-09-14T00:00:{int(elapsed):02d}+00:00", quality=quality, source_epoch=epoch,
    )


def test_cpu_definition_describes_interval_rate_and_new_semantics(capture):
    *_, plan = capture
    definition = plan.definitions[0]
    assert definition.aggregation == "rate"
    assert definition.semantics_version == 2
    if plan.device.platform == "ios":
        assert definition.source == "instruments.sysmon.cpu_time"


def test_cpu_weighted_summary_report_and_comparison_share_valid_windows(capture):
    db, session_id, metric_id, settings, request, plan = capture
    for value, duration, elapsed in [(0, 1, 1), (100, 1, 2), (0, 8, 10)]:
        db.add_collection_event(session_id, sample(metric_id, value, duration, elapsed))
    for value, duration, quality in [(99, 0, "valid"), (90, 1, "partial"), (-1, 1, "valid"), (101, 1, "valid")]:
        db.add_collection_event(session_id, sample(metric_id, value, duration, 11, quality))
    stats = db.metric_summary(session_id)[metric_id]
    assert stats == dict(count=3, min=0, max=100, avg=10, valid_duration_sec=10, partial_count=0)
    reports = ReportRenderer(Path("src/canary/templates"))
    report = reports.build_session_report_context(db, session_id)
    metric = next(row for row in report["report_metrics"] if row["metric_name"] == metric_id)
    assert metric["stats"] == stats
    assert metric["avg_text"] == "10%"
    right = db.create_session(request, plan=plan)
    db.add_collection_event(right["id"], sample(metric_id, 20))
    manager = SessionManager(settings=settings, db=db, adapter=None, event_bus=EventBus(), reports=reports)
    comparison = manager.compare_sessions(session_id, right["id"])["diff"][metric_id]
    assert comparison["left_avg"] == 10
    assert comparison["avg_delta"] == 10
    assert comparison["comparable"] is True


def test_cpu_without_valid_positive_windows_has_no_summary(capture):
    db, session_id, metric_id, *_ = capture
    db.add_collection_event(session_id, sample(metric_id, 80, window=0))
    db.add_collection_event(session_id, sample(metric_id, 80, quality="partial"))
    assert metric_id not in db.metric_summary(session_id)


def test_single_window_and_gap_do_not_interpolate_missing_time(capture):
    db, session_id, metric_id, *_ = capture
    db.add_collection_event(session_id, sample(metric_id, 20, window=2, elapsed=2))
    assert db.metric_summary(session_id)[metric_id]["avg"] == 20
    db.add_collection_event(session_id, CollectionStateEvent(
        metric_ids=[metric_id], ts="2026-09-14T00:00:03+00:00", elapsed_sec=3, state="gap", source_epoch=1,
    ))
    db.add_collection_event(session_id, sample(metric_id, 80, window=1, elapsed=10, epoch=1))
    stats = db.metric_summary(session_id)[metric_id]
    assert stats["avg"] == 40
    assert stats["valid_duration_sec"] == 3


def test_cpu_alert_ignores_invalid_windows_without_consuming_cooldown(capture):
    db, session_id, metric_id, settings, request, plan = capture
    runner = SessionRunner(
        session_id=session_id, request=request, plan=plan, settings=settings, db=db, collector=None,
        event_bus=EventBus(), reports=ReportRenderer(Path("src/canary/templates")),
    )
    for value, window, quality in [(80, 0, "valid"), (90, 1, "partial"), (101, 1, "valid")]:
        runner._check_alert(sample(metric_id, value, window, quality=quality))
    assert not db.list_alerts(session_id)
    runner._check_alert(sample(metric_id, 80))
    runner._check_alert(sample(metric_id, 90))
    alerts = db.list_alerts(session_id)
    assert len(alerts) == 1
    assert "80.0" in alerts[0]["message"]
