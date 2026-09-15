import asyncio
import json
from types import SimpleNamespace

import pytest

from canary.collectors.clock import CollectionClock
from canary.collectors.ios import IOSCollector
from canary.metric_catalog import ios_definitions
from canary.schemas import AppInfo, CapturePlan, CollectionSample, DeviceInfo, ProcessTarget
from canary.settings import Settings


def make_collector(tmp_path, groups):
    plan = CapturePlan(
        device=DeviceInfo(device_id="test", name="iPhone", cpu_core_count=6),
        app=AppInfo(app_id="com.test.app", name="App"),
        target=ProcessTarget(pid=123, process_name="App"),
        definitions=ios_definitions(groups),
    )
    collector = IOSCollector(plan, None, Settings.from_env(tmp_path))
    collector.clock = CollectionClock(start_monotonic_ns=0)
    return collector


class ScriptedStream:
    def __init__(self, records, *, on_end=None):
        self.records = records
        self.on_end = on_end
        self.stopped = False

    async def iter_objects(self):
        for record in self.records:
            yield record
        if self.on_end:
            self.on_end()

    async def iter_lines(self):
        async for record in self.iter_objects():
            yield json.dumps(record)

    async def stop(self):
        self.stopped = True


def install_streams(collector, steps):
    async def open_stream(*args):
        if not steps:
            collector.stop_event.set()
            raise AssertionError("unexpected extra stream open")
        step = steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    async def get_pid(*args):
        return collector.pid

    collector.adapter = SimpleNamespace(
        start_sysmon_stream=open_stream,
        start_network_stream=open_stream,
        start_graphics_stream=open_stream,
        start_energy_stream=open_stream,
        get_process_pid=get_pid,
    )
    delays = []

    async def wait(delay):
        delays.append(delay)

    collector._wait_for_stream_retry = wait
    return delays


def samples(collector):
    return [event for event in collector.queue._queue if isinstance(event, CollectionSample)]


@pytest.mark.asyncio
@pytest.mark.parametrize("stream,group,payload,metric,value", [
    ("sysmon", "memory", {"physFootprint": 1048576}, "phys_footprint_mb", 1),
    ("network", "network", {"app_network_kbps": 12}, "app_network_kbps", 12),
    ("graphics", "fps", {"app_fps": 60}, "app_fps", 60),
    ("energy", "energy", {"energy_impact": 3}, "app_energy_impact", 3),
])
async def test_transient_stream_failures_recover_beyond_previous_retry_limit(tmp_path, stream, group, payload, metric, value):
    collector = make_collector(tmp_path, [group])
    recovered = ScriptedStream([payload], on_end=collector.stop_event.set)
    delays = install_streams(collector, [RuntimeError("temporary disconnect") for _ in range(6)] + [recovered])

    await collector._stream_loop(stream, 0)

    assert [(event.metric_id, event.value) for event in samples(collector)] == [(metric, value)]
    assert samples(collector)[0].window_sec == 0
    assert samples(collector)[0].source_epoch > 0
    assert len(delays) == 6
    assert delays[-1] == 30
    assert all(0 < delay <= 30 for delay in delays)
    assert recovered.stopped
    states = [event for event in collector.queue._queue if event.kind == "state"]
    assert not any(event.state == "unsupported" for event in states)
    gaps = [event for event in states if event.state == "gap" and "retry_count" in event.metadata]
    assert gaps[-1].metadata["retry_count"] == 6
    assert gaps[-1].metadata["next_retry_sec"] == 30


@pytest.mark.asyncio
@pytest.mark.parametrize("stream,group,invalid,valid", [
    ("sysmon", "memory", {}, {"physFootprint": 1048576}),
    ("network", "network", {"app_network_kbps": None}, {"app_network_kbps": 12}),
    ("graphics", "fps", {"app_fps": float("nan")}, {"app_fps": 60}),
    ("energy", "energy", {"energy_impact": float("nan")}, {"energy_impact": 3}),
])
async def test_invalid_records_do_not_reset_retry_delay(tmp_path, stream, group, invalid, valid):
    collector = make_collector(tmp_path, [group])
    broken = [ScriptedStream([invalid]) for _ in range(7)]
    recovered = ScriptedStream([valid], on_end=collector.stop_event.set)
    delays = install_streams(collector, broken + [recovered])

    await collector._stream_loop(stream, 0)

    assert len(samples(collector)) == 1
    assert len(delays) == 7
    assert delays[-2:] == [30, 30]
    assert delays == sorted(delays)
    assert all(handle.stopped for handle in broken + [recovered])


@pytest.mark.asyncio
async def test_valid_sample_resets_retry_delay_and_recovery_window(tmp_path, monkeypatch):
    import canary.collectors.ios as module

    collector = make_collector(tmp_path, ["network"])
    now = [1_000_000_000]
    monkeypatch.setattr(module.time, "monotonic_ns", lambda: now[0])
    before_gap = ScriptedStream([{"app_network_kbps": 10}])
    after_gap = ScriptedStream([{"app_network_kbps": 20}], on_end=collector.stop_event.set)
    delays = install_streams(collector, [RuntimeError("temporary"), RuntimeError("temporary"), before_gap, after_gap])

    async def wait(delay):
        delays.append(delay)
        now[0] += 10_000_000_000

    collector._wait_for_stream_retry = wait
    await collector._stream_loop("network", 0)

    assert [event.value for event in samples(collector)] == [10, 20]
    assert [event.window_sec for event in samples(collector)] == [0, 0]
    assert samples(collector)[1].source_epoch > samples(collector)[0].source_epoch
    assert delays[1] > delays[0]
    assert delays[2] == delays[0]


@pytest.mark.asyncio
async def test_explicit_unsupported_stream_remains_unavailable(tmp_path):
    collector = make_collector(tmp_path, ["fps"])
    delays = install_streams(collector, [NotImplementedError("graphics service unavailable")])

    await collector._stream_loop("graphics", 0)

    states = [event for event in collector.queue._queue if event.kind == "state"]
    assert states[-1].state == "unsupported"
    assert "graphics service unavailable" in states[-1].reason
    assert not samples(collector)
    assert not delays


@pytest.mark.asyncio
async def test_energy_restart_closes_old_gauge_before_new_baseline(tmp_path):
    collector = make_collector(tmp_path, ["energy"])
    first = ScriptedStream([{"energy_impact": 3, "kIDEGaugeSecondsSinceInitialQueryKey": 1}])
    recovered = ScriptedStream([
        {"energy_impact": 2, "kIDEGaugeSecondsSinceInitialQueryKey": 1},
        {"energy_impact": 0, "kIDEGaugeSecondsSinceInitialQueryKey": 2},
    ], on_end=collector.stop_event.set)
    install_streams(collector, [first, recovered])

    await collector._stream_loop("energy", 0)

    assert [event.value for event in samples(collector)] == [3, 5]
    assert [event.window_sec for event in samples(collector)] == [0, 0]
    assert samples(collector)[1].source_epoch > samples(collector)[0].source_epoch


@pytest.mark.asyncio
async def test_recovered_sysmon_uses_two_new_cpu_snapshots(tmp_path):
    def counters(sequence, at, total, age):
        return {
            "pid": 123, "uniqueID": 77, "cpuTotalUser": total * 1_000_000_000,
            "cpuTotalSystem": 0, "procAge": age * 1_000_000_000,
            "snapshot_sequence": sequence, "received_monotonic_ns": at * 1_000_000_000,
        }

    collector = make_collector(tmp_path, ["cpu"])
    before_gap = ScriptedStream([counters(1, 1, 0, 10), counters(2, 2, 1, 11)])
    recovered = ScriptedStream([counters(1, 100, 90, 109), counters(2, 101, 91, 110)], on_end=collector.stop_event.set)
    install_streams(collector, [before_gap] + [RuntimeError("temporary") for _ in range(5)] + [recovered])

    await collector._stream_loop("sysmon", 0)

    assert [event.value for event in samples(collector)] == pytest.approx([100 / 6, 100 / 6])
    assert [event.window_sec for event in samples(collector)] == [1, 1]
    assert [event.elapsed_sec for event in samples(collector)] == [2, 101]
    assert samples(collector)[1].source_epoch > samples(collector)[0].source_epoch


@pytest.mark.asyncio
async def test_stop_wakes_stream_retry_wait(tmp_path):
    collector = make_collector(tmp_path, ["network"])
    waiting = asyncio.create_task(collector._wait_for_stream_retry(30))
    await asyncio.sleep(0)
    assert not waiting.done()
    collector.stop_event.set()
    await asyncio.wait_for(waiting, 0.2)


@pytest.mark.asyncio
async def test_stop_cancels_stream_during_retry_without_opening_again(tmp_path):
    collector = make_collector(tmp_path, ["network"])
    entered = asyncio.Event()
    install_streams(collector, [RuntimeError("temporary")])

    async def wait(delay):
        entered.set()
        await IOSCollector._wait_for_stream_retry(collector, 30)

    collector._wait_for_stream_retry = wait
    retrying = asyncio.create_task(collector._stream_loop("network", 0))
    collector.tasks["network"] = retrying
    await asyncio.wait_for(entered.wait(), 0.2)
    await asyncio.wait_for(collector.stop(), 0.2)

    assert retrying.done()
    assert not collector.tasks
    assert not collector.handles
    assert not samples(collector)
    assert not any("unexpected extra" in (event.reason or "") for event in collector._terminal)


@pytest.mark.asyncio
async def test_pid_change_cancels_old_stream_retry_and_recovers_new_target(tmp_path):
    collector = make_collector(tmp_path, ["network"])
    retrying = asyncio.Event()

    async def open_stream(device, pid):
        if pid == 123:
            raise RuntimeError("old process unavailable")
        return ScriptedStream([{"app_network_kbps": 25}], on_end=collector.stop_event.set)

    async def get_pid(*args):
        return 456

    async def wait(delay):
        retrying.set()
        await IOSCollector._wait_for_stream_retry(collector, 30)

    collector.adapter = SimpleNamespace(start_network_stream=open_stream, get_process_pid=get_pid)
    collector._wait_for_stream_retry = wait
    old_task = asyncio.create_task(collector._stream_loop("network", 0))
    collector.tasks["network"] = old_task
    await asyncio.wait_for(retrying.wait(), 0.2)
    collector.tasks["pid_watch"] = asyncio.create_task(collector._pid_watch())
    try:
        await asyncio.wait_for(collector.stop_event.wait(), 2)
        assert old_task.cancelled()
        assert [(event.value, event.metadata["pid"]) for event in samples(collector)] == [(25, 456)]
        assert samples(collector)[0].window_sec == 0
    finally:
        await collector.stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", ["network", "graphics"])
@pytest.mark.parametrize("failure", [RuntimeError("device unavailable"), asyncio.CancelledError()])
async def test_failed_stream_setup_closes_descriptor_and_removes_temporary_file(tmp_path, monkeypatch, stream, failure):
    from canary.adapters import pymobiledevice3_cli as cli

    adapter = cli.Pymobiledevice3CliAdapter(Settings.from_env(tmp_path))
    output = tmp_path / f"failed-{stream}.jsonl"
    fd = cli.os.open(output, cli.os.O_CREAT | cli.os.O_RDWR)
    monkeypatch.setattr(cli.tempfile, "mkstemp", lambda **kwargs: (fd, str(output)))
    monkeypatch.setattr(adapter, "_metric_helper_command", lambda *args: ["fake-helper"])

    async def spawn(*args):
        raise failure

    monkeypatch.setattr(adapter, "_spawn_metric_helper", spawn)
    try:
        with pytest.raises(type(failure)):
            await getattr(adapter, f"start_{stream}_stream")(DeviceInfo(device_id="test", name="Phone"), 123)
        assert not output.exists()
        with pytest.raises(OSError):
            cli.os.fstat(fd)
    finally:
        try:
            cli.os.close(fd)
        except OSError:
            pass
