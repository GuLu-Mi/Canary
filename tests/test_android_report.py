from pathlib import Path

import pytest

from canary.adapters.android import android_definitions
from canary.db import Database
from canary.reporting import ReportRenderer
from canary.schemas import AppInfo, CapturePlan, CaptureRequest, CollectionSample, DeviceInfo, MetricDefinition, ProcessTarget


def test_android_report_keeps_scope_target_exact_times_and_network_directions(tmp_path):
    db = Database(tmp_path / "new.sqlite")
    definitions = android_definitions()
    definitions["android_screen_fps"] = MetricDefinition(
        metric_id="android_screen_fps",
        group="fps",
        label="屏幕帧率",
        unit="FPS",
        scope="device",
        source="android.surfaceflinger.frametimeline",
        normalization="presented_display_frames_per_second",
        aggregation="rate",
        order=40,
    )
    ids = ["android_screen_fps", "android_uid_rx_kibps", "android_uid_tx_kibps", "android_uid_total_kibps"]
    plan = CapturePlan(
        device=DeviceInfo(device_id="test", platform="android", name="Samsung", os_version="16"),
        app=AppInfo(app_id="com.example.app", name="Video <App>", version="2", uid=10001, user_id=0),
        target=ProcessTarget(pid=12, starttime=99, uid=10001, process_name="com.example.app"),
        definitions=[definitions[k] for k in ids],
    )
    session = db.create_session(
        CaptureRequest(device_id="test", app_id=plan.app.app_id, groups=["fps", "network"]),
        plan=plan,
        app_name=plan.app.name,
        device_name=plan.device.name,
    )
    db.update_session_status(session["id"], status="running", started_at="2026-09-11T00:00:00.900000+00:00")
    for metric, value in zip(ids, [30, 2, 1, 3]):
        db.add_collection_event(
            session["id"], CollectionSample(metric_id=metric, ts="2026-09-11T00:00:02+00:00", elapsed_sec=1.1, window_sec=1, value=value)
        )
    db.update_session_status(session["id"], status="finished", ended_at="2026-09-11T00:00:02.100000+00:00")
    renderer = ReportRenderer(Path("src/canary/templates"))
    context = renderer.build_session_report_context(db, session["id"])
    assert [m["metric_name"] for m in context["report_metrics"]] == ["android_screen_fps", "android_uid_total_kibps"]
    network = context["report_metrics"][1]
    assert network["chart_payload"]["started_at"].endswith(".900000+00:00")
    assert network["chart_payload"]["directions"]["rx"][0]["value"] == 2
    assert network["scope_label"] == "应用 UID"
    html = renderer.render_session_report_html(db, session["id"])
    assert "Video &lt;App&gt;" in html and "初始内容图层" not in html
    assert context["report_metrics"][0]["label"] == "屏幕帧率"
    assert context["report_metrics"][0]["context"] == "设备屏幕"
    assert "屏幕帧率" in html and "设备屏幕" in html
    assert "Android 16" in html
    assert "耗电单位为分" not in html


@pytest.mark.parametrize(
    "platform, frame_id, title, scope, source, normalization, frame_context",
    [
        ("ios", "app_fps", "屏幕帧率", "device", "instruments.graphics", "frames_per_second", "设备屏幕"),
        (
            "android",
            "android_screen_fps",
            "屏幕帧率",
            "device",
            "android.surfaceflinger.frametimeline",
            "presented_display_frames_per_second",
            "设备屏幕",
        ),
    ],
)
def test_report_uses_shared_names_and_order_but_preserves_definition_snapshots(
    tmp_path, platform, frame_id, title, scope, source, normalization, frame_context
):
    from canary.metric_catalog import ios_definitions

    db = Database(tmp_path / "report.sqlite")
    if platform == "android":
        definitions = android_definitions()
        ids = ["android_pss_mib", "android_rss_mib", frame_id]
        labels = [("PSS", 21), ("RSS", 20), ("应用帧率", 30)]
        contexts = ["PSS · 主进程", "RSS · 主进程", frame_context]
    else:
        definitions = {d.metric_id: d for d in ios_definitions(["memory", "fps"])}
        ids = ["phys_footprint_mb", "resident_size_mb", "app_fps"]
        labels = [("物理内存", 20), ("常驻内存", 30), ("屏幕帧率", 40)]
        contexts = ["Footprint · 主进程", "RSS · 主进程", "设备屏幕"]
    definitions[frame_id] = MetricDefinition(
        metric_id=frame_id,
        group="fps",
        label="帧率",
        unit="FPS",
        scope=scope,
        source=source,
        normalization=normalization,
        aggregation="rate",
        order=40,
    )
    plan = CapturePlan(
        device=DeviceInfo(device_id="test", platform=platform, name="Phone"),
        app=AppInfo(app_id="com.example.app", name="Example"),
        target=ProcessTarget(pid=12, process_name="com.example.app"),
        definitions=[definitions[name].model_copy(update={"label": label, "order": order}) for name, (label, order) in zip(ids, labels)],
    )
    session = db.create_session(CaptureRequest(device_id="test", app_id=plan.app.app_id, groups=["memory", "fps"]), plan=plan)
    before = db.get_metric_definitions(session["id"])
    context = ReportRenderer(Path("src/canary/templates")).build_session_report_context(db, session["id"])
    items = context["report_metrics"]
    assert [item["metric_name"] for item in items] == ids
    assert [item["label"] for item in items] == ["内存占用", "常驻内存", title]
    assert [item["context"] for item in items] == contexts
    assert [item["unit"] for item in items] == [definitions[name].unit for name in ids]
    assert db.get_metric_definitions(session["id"]) == before
