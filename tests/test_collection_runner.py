import asyncio
from pathlib import Path

import pytest

from canary.db import Database
from canary.event_bus import EventBus
from canary.metric_catalog import ios_definitions
from canary.reporting import ReportRenderer
from canary.schemas import AppInfo, CapturePlan, CaptureRequest, CollectionSample, DeviceInfo, ProcessTarget
from canary.settings import Settings


class Collector:
    def __init__(self):
        self.stopped = asyncio.Event()

    async def events(self):
        ts, elapsed, _ = self.clock.stamp()
        yield CollectionSample(metric_id="cpu_usage", ts=ts, elapsed_sec=elapsed, window_sec=0, value=12.5)
        await self.stopped.wait()

    async def stop(self):
        self.stopped.set()


@pytest.mark.asyncio
async def test_runner_persists_same_event_as_websocket_and_finishes_report(tmp_path):
    from canary.session_runner import SessionRunner

    settings = Settings.from_env(tmp_path)
    db = Database(settings.db_path)
    request = CaptureRequest(device_id="dev", app_id="app", groups=["cpu"], duration_sec=1)
    plan = CapturePlan(
        device=DeviceInfo(device_id="dev", name="phone"),
        app=AppInfo(app_id="app", name="App"),
        target=ProcessTarget(pid=1, process_name="app"),
        definitions=ios_definitions(["cpu"]),
    )
    session = db.create_session(request, plan=plan)
    bus = EventBus()
    queue = bus.subscribe(session["id"])
    collector = Collector()
    runner = SessionRunner(
        session_id=session["id"],
        request=request,
        plan=plan,
        settings=settings,
        db=db,
        collector=collector,
        event_bus=bus,
        reports=ReportRenderer(Path("src/canary/templates")),
    )
    await asyncio.wait_for(runner.run(), 3)
    messages = []
    while not queue.empty():
        messages.append(queue.get_nowait())
    emitted = next(m for m in messages if m["type"] == "metric.sample")
    stored = db.list_metrics(session["id"])[0]
    assert stored["ts"] == emitted["ts"]
    assert stored["elapsed_sec"] == emitted["elapsed_sec"]
    assert stored["value"] == 12.5
    assert collector.stopped.is_set()
    assert runner.finished_event.is_set()
    assert Path(db.get_session(session["id"])["report_html_path"]).exists()


@pytest.mark.asyncio
async def test_screen_preparation_is_info_while_real_disconnect_is_warning(tmp_path):
    from canary.adapters.android import android_definitions
    from canary.schemas import CollectionStateEvent
    from canary.session_runner import SessionRunner

    class TransitionCollector:
        async def events(self):
            for state, reason in [("starting", "正在准备屏幕帧率"), ("gap", "设备连接已断开，请检查 USB 连接")]:
                yield CollectionStateEvent(
                    metric_ids=["android_screen_fps"], ts="2026-09-11T08:00:05+00:00", elapsed_sec=5, state=state, reason=reason
                )

    settings = Settings.from_env(tmp_path)
    db = Database(settings.db_path)
    request = CaptureRequest(device_id="dev", app_id="app", groups=["fps"])
    plan = CapturePlan(
        device=DeviceInfo(device_id="dev", platform="android", name="Phone"),
        app=AppInfo(app_id="app", name="App"),
        target=ProcessTarget(pid=1, process_name="app"),
        definitions=[android_definitions()["android_screen_fps"]],
    )
    session = db.create_session(request, plan=plan)
    bus = EventBus()
    queue = bus.subscribe(session["id"])
    runner = SessionRunner(
        session_id=session["id"],
        request=request,
        plan=plan,
        settings=settings,
        db=db,
        collector=TransitionCollector(),
        event_bus=bus,
        reports=ReportRenderer(Path("src/canary/templates")),
    )
    await runner._consume()
    logs = db.list_logs(session["id"])
    assert [(entry["level"], entry["message"]) for entry in logs] == [
        ("INFO", "正在准备屏幕帧率"),
        ("WARNING", "设备连接已断开，请检查 USB 连接"),
    ]
    messages = [queue.get_nowait(), queue.get_nowait()]
    assert [message["state"] for message in messages] == ["starting", "gap"]


@pytest.mark.asyncio
async def test_real_late_frame_updates_one_persisted_window_and_publishes_same_correction(tmp_path):
    from canary.adapters.android import android_definitions
    from canary.collectors.android_frametimeline import FrameTimelineDecoder
    from canary.session_runner import SessionRunner

    raw = Path("tests/fixtures/android/samsung_android16_idle_resume_frames.perfetto-trace").read_bytes()
    decoder = FrameTimelineDecoder()
    windows = []
    for offset in range(0, len(raw), 4096):
        windows.extend(decoder.feed(raw[offset : offset + 4096]))
    windows.extend(decoder.finish())
    origin = windows[0].end_boottime_ns - windows[0].window_ns

    class ReplayCollector:
        def __init__(self):
            from canary.collectors.clock import CollectionClock

            self.clock = CollectionClock()

        async def events(self):
            for window in windows:
                at = self.clock.start_monotonic_ns + window.end_boottime_ns - origin
                ts, elapsed, duration = self.clock.stamp(at, window.window_ns)
                yield CollectionSample(
                    metric_id="android_screen_fps",
                    ts=ts,
                    elapsed_sec=elapsed,
                    window_sec=duration,
                    value=window.value,
                    metadata={"window_revision": window.revision},
                )

    settings = Settings.from_env(tmp_path)
    db = Database(settings.db_path)
    request = CaptureRequest(device_id="phone", app_id="app", groups=["fps"])
    plan = CapturePlan(
        device=DeviceInfo(device_id="phone", name="Phone", platform="android"),
        app=AppInfo(app_id="app", name="App"),
        target=ProcessTarget(pid=1, process_name="app"),
        definitions=[android_definitions()["android_screen_fps"]],
    )
    session = db.create_session(request, plan=plan)
    bus = EventBus()
    queue = bus.subscribe(session["id"])
    runner = SessionRunner(
        session_id=session["id"],
        request=request,
        plan=plan,
        settings=settings,
        db=db,
        collector=ReplayCollector(),
        event_bus=bus,
        reports=ReportRenderer(Path("src/canary/templates")),
    )
    await runner._consume()
    rows = db.list_metrics(session["id"])
    assert len(rows) == 181
    assert sum(row["value"] * row["window_sec"] for row in rows) == pytest.approx(5626)
    messages = []
    while not queue.empty():
        messages.append(queue.get_nowait())
    samples = [event for event in messages if event["type"] == "metric.sample"]
    assert len(samples) == 182
    revised = next(event for event in samples if event["payload"]["window_revision"])
    saved = next(row for row in rows if row["ts"] == revised["ts"])
    assert saved["value"] == revised["value"] == 2
    assert saved["payload"]["window_revision"] == revised["payload"]["window_revision"] == 1
    assert not any(event.get("state") in {"gap", "unsupported"} for event in messages)
    assert not db.list_logs(session["id"])
    db._conn.close()
