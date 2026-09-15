import asyncio
import time
from types import SimpleNamespace

import pytest

from canary.adapters.android import android_definitions
from canary.collectors.android import AndroidCollector
from canary.collectors.android_screen import ScreenFrameUnavailableError
from canary.schemas import CapturePlan, DeviceInfo, AppInfo, ProcessTarget

FPS = "android_screen_fps"


def plan_for(*ids):
    return CapturePlan(
        device=DeviceInfo(device_id="test", platform="android", name="Phone", api_level=36),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001),
        target=ProcessTarget(pid=0, process_name="com.example.app", uid=10001),
        definitions=[android_definitions()[name] for name in ids],
        intervals_ms={"fps": 1000},
    )


class Source:
    instances = []

    def __init__(self, adb, serial):
        self.stopped = asyncio.Event()
        self.stopping = False
        self.closed = False
        self.instances.append(self)

    async def samples(self):
        try:
            yield self.sample(24)
            await self.stopped.wait()
            yield self.sample(12, 500_000_000)
        finally:
            self.closed = True

    def sample(self, value, window_ns=1_000_000_000):
        return SimpleNamespace(
            value=value,
            at_monotonic_ns=time.monotonic_ns(),
            window_ns=window_ns,
            end_boottime_ns=100_000_000_000,
            clock_uncertainty_ns=10_000_000,
            revision=0,
        )

    async def stop(self):
        self.stopping = True
        self.stopped.set()

    async def close(self):
        await self.stop()
        self.closed = True


@pytest.mark.asyncio
async def test_screen_only_capture_has_no_app_lookup_and_flushes_on_stop(monkeypatch):
    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", Source)

    class Adb:
        async def shell(self, *args, **kwargs):
            raise AssertionError("screen frames must not poll app PID, focus, layers, or gfxinfo")

    async def identity():
        raise AssertionError("screen-only capture must not depend on app identity")

    collector = AndroidCollector(plan_for(FPS), Adb(), "serial", validate_identity=identity)
    events = []
    async with asyncio.timeout(1):
        async for event in collector.events():
            events.append(event)
            if event.kind == "sample" and event.value == 24:
                await collector.stop()
    samples = [e for e in events if e.kind == "sample"]
    assert [e.value for e in samples] == [24, 12]
    assert samples[-1].window_sec == 0.5
    assert all(e.source_epoch == 0 for e in samples)
    assert Source.instances[-1].closed
    assert all(t.done() for t in collector._tasks)


@pytest.mark.asyncio
async def test_app_process_replacement_does_not_change_screen_generation():
    async def replace():
        return ProcessTarget(pid=22, starttime=100, process_name="com.example.app", uid=10001)

    collector = AndroidCollector(plan_for(FPS, "android_cpu_usage"), None, "serial", resolve_target=replace)
    await collector._refresh_target({"android_cpu_usage"})
    assert collector._source_epochs[FPS] == 0
    assert collector._source_epochs["android_cpu_usage"] == 1
    assert all(FPS not in e.metric_ids for e in collector._queue._queue if e.kind == "state")


@pytest.mark.asyncio
async def test_screen_source_failure_leaves_other_metrics_running(monkeypatch):
    class BrokenSource(Source):
        async def samples(self):
            if False:
                yield
            raise ScreenFrameUnavailableError("当前系统未提供屏幕帧率数据")

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", BrokenSource)
    collector = AndroidCollector(plan_for(FPS, "android_rss_mib"), None, "serial")

    async def memory():
        await collector._sample("android_rss_mib", 100, time.monotonic_ns(), 0)

    collector._proc = memory
    events = []
    async with asyncio.timeout(1):
        async for event in collector.events():
            events.append(event)
            failed = any(e.kind == "state" and e.state == "unsupported" and FPS in e.metric_ids for e in events)
            if failed and any(e.kind == "sample" for e in events):
                assert collector._fatal is None
                await collector.stop()
    assert not any(e.kind == "sample" and e.metric_id == FPS for e in events)


@pytest.mark.asyncio
async def test_late_window_correction_keeps_its_time_and_does_not_interrupt_other_metrics(monkeypatch):
    class LateSource(Source):
        async def samples(self):
            original = self.sample(1)
            yield original
            correction = SimpleNamespace(**{**vars(original), "value": 2, "revision": 1})
            yield correction
            yield self.sample(30)

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", LateSource)
    collector = AndroidCollector(plan_for(FPS, "android_rss_mib"), None, "serial")
    await collector._screen_fps()
    events = list(collector._queue._queue)
    samples = [event for event in events if event.kind == "sample"]
    assert [sample.value for sample in samples] == [1, 2, 30]
    assert samples[1].metadata["window_revision"] == 1
    assert samples[1].ts == samples[0].ts and samples[1].elapsed_sec == samples[0].elapsed_sec
    assert all(sample.source_epoch == 0 for sample in samples)
    assert not any(event.kind == "state" and event.state in {"gap", "unsupported"} for event in events)
    assert collector._source_epochs["android_rss_mib"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["global", "buffer_loss", "read_timeout"])
async def test_trace_failure_restarts_screen_trace_without_disabling_other_metrics(monkeypatch, failure):
    from canary.collectors.android_frametimeline import FrameTimelineDecoder
    from test_android_frametimeline import message, packet, uint

    sources = []

    class RecoveringSource(Source):
        def __init__(self, *args):
            super().__init__(*args)
            sources.append(self)

        async def samples(self):
            try:
                if len(sources) == 1:
                    yield self.sample(24)
                    decoder = FrameTimelineDecoder()
                    decoder.feed(packet(message(35, uint(8, 4))))
                    if failure == "global":
                        decoder.feed(packet(message(35, uint(8, 5))))
                    elif failure == "buffer_loss":
                        decoder.feed(packet(message(35, message(1, uint(3, 1)))))
                    else:
                        raise RuntimeError("temporary trace read timeout")
                else:
                    assert sources[0].closed
                    yield self.sample(30)
                    await self.stopped.wait()
            finally:
                self.closed = True

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", RecoveringSource)
    collector = AndroidCollector(plan_for(FPS, "android_rss_mib"), None, "serial")

    async def skip_delay(delay):
        pass

    monkeypatch.setattr(collector, "_wait_for_retry", skip_delay, raising=False)
    task = asyncio.create_task(collector._screen_fps())
    collector._screen_task = task
    collector._tasks = [task]
    events = []
    try:
        async with asyncio.timeout(1):
            while True:
                event = await collector._queue.get()
                events.append(event)
                if event.kind == "sample" and event.value == 30:
                    break
        samples = [e for e in events if e.kind == "sample"]
        assert [e.value for e in samples] == [24, 30]
        assert [e.source_epoch for e in samples] == [0, 1]
        gap = next(e for e in events if e.kind == "state" and e.state == "gap")
        assert gap.metadata["next_retry_sec"] == 1
        if failure == "global":
            assert gap.metadata["global_discard_before"] == {8: 4, 9: 0}
            assert gap.metadata["global_discard_after"] == {8: 5, 9: 0}
        assert not any(e.kind == "state" and e.state == "unsupported" for e in events)
        assert collector._source_epochs["android_rss_mib"] == 0
    finally:
        await collector.stop()
    assert all(source.closed for source in sources)


@pytest.mark.asyncio
async def test_stopping_during_screen_retry_does_not_create_another_trace(monkeypatch):
    sources = []

    class UnreadableSource(Source):
        async def samples(self):
            sources.append(self)
            self.closed = True
            if False:
                yield
            raise RuntimeError("temporary trace read timeout")

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", UnreadableSource)
    collector = AndroidCollector(plan_for(FPS), None, "serial")
    async with asyncio.timeout(1):
        async for event in collector.events():
            if event.kind == "state" and event.state == "gap":
                await collector.stop()
    assert len(sources) == 1
    assert all(t.done() for t in collector._tasks)


@pytest.mark.asyncio
async def test_uncertain_remote_trace_cleanup_does_not_start_another_source(monkeypatch):
    from canary.collectors.android_screen import ScreenFrameCleanupError

    sources = []

    class CleanupFailed(Source):
        async def samples(self):
            sources.append(self)
            if False:
                yield
            raise ScreenFrameCleanupError("cannot confirm remote trace stopped")

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", CleanupFailed)
    collector = AndroidCollector(plan_for(FPS), None, "serial")
    await collector._screen_fps()
    assert len(sources) == 1
    assert any(e.kind == "state" and e.state == "unsupported" for e in collector._queue._queue)


@pytest.mark.asyncio
async def test_final_frame_validation_failure_on_stop_records_gap_without_retry(monkeypatch):
    from canary.collectors.android_frametimeline import FrameTimelineError

    sources = []

    class InvalidTail(Source):
        async def samples(self):
            sources.append(self)
            try:
                yield self.sample(24)
                await self.stopped.wait()
                raise FrameTimelineError("final trace missing data")
            finally:
                self.closed = True

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", InvalidTail)
    collector = AndroidCollector(plan_for(FPS), None, "serial")
    events = []
    async with asyncio.timeout(1):
        async for event in collector.events():
            events.append(event)
            if event.kind == "sample":
                await collector.stop()
    assert len(sources) == 1 and sources[0].closed
    assert len([e for e in events if e.kind == "sample"]) == 1
    assert any(e.kind == "state" and e.state == "gap" and e.metadata["next_retry_sec"] is None for e in events)


@pytest.mark.asyncio
async def test_collector_stop_joins_shielded_cleanup_after_reader_cancellation(monkeypatch):
    from canary.collectors.android_screen import ScreenFrameSource

    cleanup_entered, release_cleanup = asyncio.Event(), asyncio.Event()
    sources = []

    class SlowCleanup(Source):
        close = ScreenFrameSource.close

        def __init__(self, *args):
            super().__init__(*args)
            self._close_task = None
            sources.append(self)

        async def samples(self):
            try:
                yield self.sample(24)
                raise RuntimeError("temporary stream failure")
            finally:
                await self.close()

        async def stop(self):
            raise RuntimeError("remote stop temporarily unconfirmed")

        async def _close(self):
            cleanup_entered.set()
            await release_cleanup.wait()
            self.closed = True

    monkeypatch.setattr("canary.collectors.android.ScreenFrameSource", SlowCleanup)
    collector = AndroidCollector(plan_for(FPS), None, "serial")
    task = asyncio.create_task(collector._screen_fps())
    collector._screen_task = task
    collector._tasks = [task]
    await asyncio.wait_for(cleanup_entered.wait(), 0.5)
    stopping = asyncio.create_task(collector.stop())
    try:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(asyncio.shield(stopping), 0.03)
    finally:
        release_cleanup.set()
        await asyncio.wait_for(stopping, 0.5)
        await sources[0]._close_task
    assert sources[0].closed and sources[0]._close_task.done()
    assert task.done()
