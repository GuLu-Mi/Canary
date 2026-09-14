import asyncio
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from canary.collectors.clock import CollectionClock
from canary.collectors.ios import IOSCollector
from canary.metric_catalog import ios_definitions
from canary.schemas import AppInfo, CapturePlan, CollectionSample, DeviceInfo, ProcessTarget
from canary.settings import Settings


def payload(index, **changes):
    return {
        "pid": 123, "uniqueID": 77, "cpuTotalUser": index * 1_000_000_000,
        "cpuTotalSystem": 0, "procAge": (9 + index) * 1_000_000_000,
        "cpuUsage": 100, "received_monotonic_ns": (19 + index) * 1_000_000_000,
        "snapshot_sequence": index, "physFootprint": 1048576, "memResidentSize": 2097152,
        **changes,
    }


def collector_for(tmp_path, cores=6, adapter=None):
    plan = CapturePlan(
        device=DeviceInfo(device_id="test", name="iPhone", cpu_core_count=cores),
        app=AppInfo(app_id="com.test.app", name="App"),
        target=ProcessTarget(pid=123, process_name="App"),
        definitions=ios_definitions(["cpu", "memory"]),
    )
    result = IOSCollector(plan, adapter, Settings.from_env(tmp_path))
    result.clock = CollectionClock(start_monotonic_ns=0)
    return result


def cpu_samples(collector):
    return [e for e in collector.queue._queue if isinstance(e, CollectionSample) and e.metric_id == "cpu_usage"]


@pytest.mark.asyncio
async def test_batch_delivery_preserves_device_windows_and_helper_times(tmp_path):
    collector = collector_for(tmp_path)
    for index in [1, 2, 3]:
        await collector._parse("sysmon", payload(index))
    samples = cpu_samples(collector)
    assert len(samples) == 2
    assert [s.value for s in samples] == pytest.approx([16.6666666667, 16.6666666667])
    assert [s.window_sec for s in samples] == [1, 1]
    assert [s.elapsed_sec for s in samples] == [21, 22]


@pytest.mark.asyncio
async def test_cpu_gap_rebuilds_baseline_and_keeps_memory(tmp_path):
    collector = collector_for(tmp_path)
    await collector._parse("sysmon", payload(1))
    await collector._parse("sysmon", payload(2))
    await collector._state("sysmon", "gap", "lost")
    await collector._parse("sysmon", payload(1))  # restarted helper
    await collector._parse("sysmon", payload(2))
    samples = cpu_samples(collector)
    assert len(samples) == 2
    assert samples[1].source_epoch > samples[0].source_epoch
    assert samples[1].window_sec == 1
    await collector._parse("sysmon", payload(3, procAge=None))
    assert len(cpu_samples(collector)) == 2
    memory = [e for e in collector.queue._queue if isinstance(e, CollectionSample) and e.metric_id == "phys_footprint_mb"]
    assert len(memory) == 5


@pytest.mark.asyncio
async def test_duplicate_or_reordered_records_cannot_add_cpu_windows(tmp_path):
    collector = collector_for(tmp_path)
    for index in [1, 2, 2, 1, 3, 4]:
        await collector._parse("sysmon", payload(index))
    samples = cpu_samples(collector)
    assert len(samples) == 2
    assert all(s.window_sec == 1 for s in samples)


@pytest.mark.asyncio
async def test_helper_filters_pid_preserves_counters_and_stops_on_identity_change(tmp_path, monkeypatch):
    from canary import metric_stream_helper as helper

    class Monitor:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): self.closed = True
        async def iter_processes(self):
            yield [payload(1, pid=456), payload(1)]
            yield [payload(2)]
            yield [payload(3, uniqueID=88)]
    monitor = Monitor()
    provider = Monitor()
    monkeypatch.setattr(helper, "DvtProvider", lambda _: provider)
    monkeypatch.setattr(helper, "Sysmontap", SimpleNamespace(create=AsyncMock(return_value=monitor)), raising=False)
    output = tmp_path / "sysmon.jsonl"
    with pytest.raises(RuntimeError, match="identity"):
        await helper.stream_sysmon_metrics(object(), 123, output, interval_ms=1000)
    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert [row["cpuTotalUser"] for row in rows] == [1_000_000_000, 2_000_000_000]
    assert [row["snapshot_sequence"] for row in rows] == [1, 2]
    assert all(row["pid"] == 123 and row["received_monotonic_ns"] > 0 for row in rows)
    assert monitor.closed and provider.closed


@pytest.mark.asyncio
async def test_helper_missing_cpu_fields_still_delivers_memory(tmp_path, monkeypatch):
    from canary import metric_stream_helper as helper

    class Monitor:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def iter_processes(self):
            yield [{"pid": 123, "physFootprint": 1048576}]
    monkeypatch.setattr(helper, "DvtProvider", lambda _: Monitor())
    monkeypatch.setattr(helper, "Sysmontap", SimpleNamespace(create=AsyncMock(return_value=Monitor())), raising=False)
    output = tmp_path / "sysmon.jsonl"
    await helper.stream_sysmon_metrics(object(), 123, output, interval_ms=1000)
    assert json.loads(output.read_text())["physFootprint"] == 1048576


@pytest.mark.asyncio
async def test_sysmon_adapter_uses_counter_preserving_helper(tmp_path, monkeypatch):
    from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter

    adapter = Pymobiledevice3CliAdapter(Settings.from_env(tmp_path))
    device = DeviceInfo(device_id="test", name="iPhone", os_version="18.0")
    adapter._native_ids["test"] = "native-id"
    commands = []
    async def spawn(command, output):
        commands.append(command)
        output.unlink(missing_ok=True)
        return "stream"
    monkeypatch.setattr(adapter, "_spawn_metric_helper", spawn)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(side_effect=RuntimeError("unexpected direct CLI")))
    assert await adapter.start_sysmon_stream(device, 123, 1000) == "stream"
    module_index = commands[0].index("-m") + 1
    assert commands[0][module_index:module_index + 2] == ["canary.metric_stream_helper", "sysmon"]
    assert commands[0][-2:] == ["--interval", "1000"]


@pytest.mark.asyncio
async def test_core_lookup_recovers_without_blocking_memory(tmp_path):
    adapter = SimpleNamespace(get_device_hardware_info=AsyncMock(side_effect=[
        RuntimeError("temporary"), {}, {"hardware": {"numberOfPhysicalCpus": 6}},
    ]))
    collector = collector_for(tmp_path, cores=None, adapter=adapter)
    delays = []
    async def wait(delay):
        delays.append(delay)
        await collector._parse("sysmon", payload(1))
    collector._wait_for_cpu_retry = wait
    await collector._ensure_cpu_core_count()
    assert collector.device.cpu_core_count == 6
    assert delays == [1, 2]
    assert not cpu_samples(collector)
    memory = [e for e in collector.queue._queue if isinstance(e, CollectionSample)]
    assert len(memory) == 4
    await collector._parse("sysmon", payload(2))
    assert not cpu_samples(collector)
    await collector._parse("sysmon", payload(3))
    assert cpu_samples(collector)[0].value == pytest.approx(100 / 6)


@pytest.mark.asyncio
async def test_core_lookup_retries_invalid_values_with_bounded_frequency(tmp_path):
    adapter = SimpleNamespace(get_device_hardware_info=AsyncMock(return_value={"hardware": {"numberOfPhysicalCpus": True}}))
    collector = collector_for(tmp_path, cores=None, adapter=adapter)
    delays = []
    async def wait(delay):
        delays.append(delay)
        if len(delays) == 7:
            collector.stop_event.set()
    collector._wait_for_cpu_retry = wait
    await collector._ensure_cpu_core_count()
    assert collector.device.cpu_core_count is None
    assert delays == [1, 2, 5, 10, 30, 30, 30]
    gaps = [e for e in collector.queue._queue if e.kind == "state" and e.state == "gap"]
    assert len(gaps) == 1
    assert gaps[0].metadata["retry_count"] == 1
    assert gaps[0].metadata["next_retry_sec"] == 1
    assert gaps[0].metadata["next_retry_monotonic_ns"] > 0


@pytest.mark.asyncio
async def test_known_core_count_needs_no_hardware_query(tmp_path):
    async def query(device):
        raise AssertionError("cached core count should not be queried")
    collector = collector_for(tmp_path, adapter=SimpleNamespace(get_device_hardware_info=query))
    await collector._ensure_cpu_core_count()
    assert collector.device.cpu_core_count == 6


@pytest.mark.asyncio
async def test_recovered_core_count_survives_forced_discovery_and_next_capture(tmp_path):
    from pathlib import Path

    from fake_ios import FakeIOSAdapter
    from canary.db import Database
    from canary.event_bus import EventBus
    from canary.reporting import ReportRenderer
    from canary.schemas import CaptureRequest
    from canary.services import SessionManager
    from canary.session_runner import SessionRunner

    class Adapter(FakeIOSAdapter):
        async def list_devices(self):
            devices = await super().list_devices()
            devices[0].cpu_core_count = None
            return devices

    settings = Settings.from_env(tmp_path)
    db = Database(settings.db_path)
    try:
        adapter = Adapter()
        adapter.get_device_hardware_info = AsyncMock(return_value={"hardware": {"numberOfPhysicalCpus": 6}})
        bus, reports = EventBus(), ReportRenderer(Path("src/canary/templates"))
        manager = SessionManager(settings=settings, db=db, adapter=adapter, event_bus=bus, reports=reports)
        device = (await manager.discover(force=True)).devices[0]
        request = CaptureRequest(device_id=device.device_id, app_id="com.demo.shopping", groups=["cpu"])
        first_plan = await manager.preflight(request)
        first = IOSCollector(first_plan, adapter, settings)
        await first._ensure_cpu_core_count()
        assert first.device.cpu_core_count == 6

        class RecoveryEvents:
            async def events(self):
                while not first.queue.empty():
                    yield first.queue.get_nowait()

        session = db.create_session(request, plan=first_plan)
        runner = SessionRunner(
            session_id=session["id"], request=request, plan=first_plan, settings=settings, db=db,
            collector=RecoveryEvents(), event_bus=bus, reports=reports,
        )
        await runner._consume()
        discovered = (await manager.discover(force=True)).devices[0]
        assert discovered is not first.device
        assert discovered.cpu_core_count == 6
        next_plan = await manager.preflight(request)
        next_collector = IOSCollector(next_plan, adapter, settings)
        adapter.get_device_hardware_info.side_effect = AssertionError("cached core count should survive discovery")
        await next_collector._ensure_cpu_core_count()
        assert adapter.get_device_hardware_info.await_count == 1
    finally:
        db._conn.close()


@pytest.mark.asyncio
async def test_sysmon_setup_failure_removes_created_temp_file(tmp_path, monkeypatch):
    from canary.adapters import pymobiledevice3_cli as cli

    adapter = cli.Pymobiledevice3CliAdapter(Settings.from_env(tmp_path))
    output = tmp_path / "failed-sysmon.jsonl"
    fd = cli.os.open(output, cli.os.O_CREAT | cli.os.O_RDWR)
    monkeypatch.setattr(cli.tempfile, "mkstemp", lambda **kwargs: (fd, str(output)))
    monkeypatch.setattr(adapter, "_metric_helper_command", lambda *args: (_ for _ in ()).throw(RuntimeError("device missing")))
    with pytest.raises(RuntimeError, match="device missing"):
        await adapter.start_sysmon_stream(DeviceInfo(device_id="missing", name="Phone"), 123, 1000)
    assert not output.exists()


@pytest.mark.asyncio
async def test_stop_cancels_pending_hardware_query(tmp_path):
    entered, cancelled = asyncio.Event(), asyncio.Event()
    async def query(device):
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
    collector = collector_for(tmp_path, cores=None, adapter=SimpleNamespace(get_device_hardware_info=query))
    collector._cpu_core_task = asyncio.create_task(collector._ensure_cpu_core_count())
    await asyncio.wait_for(entered.wait(), 1)
    await asyncio.wait_for(collector.stop(), 1)
    assert cancelled.is_set()
    assert collector._cpu_core_task is None


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [False, True])
async def test_cli_timeout_and_cancellation_reap_child_process(tmp_path, monkeypatch, cancel):
    import sys
    from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter

    adapter = Pymobiledevice3CliAdapter(Settings.from_env(tmp_path))
    original_spawn = asyncio.create_subprocess_exec
    spawned = []
    entered = asyncio.Event()
    async def spawn(*args, **kwargs):
        process = await original_spawn(*args, **kwargs)
        spawned.append(process)
        entered.set()
        return process
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    task = asyncio.create_task(adapter._run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=60 if cancel else 0.05))
    await entered.wait()
    try:
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else TimeoutError):
            await task
        assert spawned[0].returncode is not None
    finally:
        if spawned[0].returncode is None:
            spawned[0].kill()
            await spawned[0].wait()
