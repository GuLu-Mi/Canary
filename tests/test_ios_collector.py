import asyncio

import pytest

from fake_ios import FakeIOSAdapter
from canary.metric_catalog import ios_definitions
from canary.schemas import AppInfo, CapturePlan, CollectionSample, DeviceInfo, ProcessTarget
from canary.settings import Settings


@pytest.mark.asyncio
async def test_ios_collector_emits_normalized_events_and_stops(tmp_path):
    from canary.collectors.ios import IOSCollector

    settings = Settings.from_env(tmp_path)
    settings.sysmon_interval_ms = 20
    device = DeviceInfo(device_id="test-ios", name="iPhone", cpu_core_count=6)
    plan = CapturePlan(
        device=device,
        app=AppInfo(app_id="com.demo.app", name="Demo"),
        target=ProcessTarget(pid=123, process_name="com.demo.app"),
        definitions=ios_definitions(["cpu", "memory"]),
    )
    collector = IOSCollector(plan, FakeIOSAdapter(), settings)
    events = collector.events()
    samples = []
    try:
        async with asyncio.timeout(3):
            async for event in events:
                if isinstance(event, CollectionSample):
                    samples.append(event)
                if len(samples) == 3:
                    break
        assert {s.metric_id for s in samples} == {"cpu_usage", "phys_footprint_mb", "resident_size_mb"}
        cpu = next(s for s in samples if s.metric_id == "cpu_usage")
        assert 0 < cpu.value < 20
        assert cpu.elapsed_sec >= 0
    finally:
        await collector.stop()
        await events.aclose()
    assert not collector.tasks


def test_ios_adapter_does_not_pass_public_device_id_to_cli(tmp_path):
    from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
    from canary.adapters.base import AdapterError

    adapter = Pymobiledevice3CliAdapter(Settings.from_env(tmp_path))
    device = DeviceInfo(device_id="opaque", name="phone")
    with pytest.raises(AdapterError):
        adapter._device_args(device)
    adapter._native_ids["opaque"] = "native-udid"
    assert adapter._device_args(device) == ["--udid", "native-udid"]


@pytest.mark.asyncio
async def test_ios_recovery_window_excludes_outage_and_changes_epoch(tmp_path, monkeypatch):
    from canary.collectors.ios import IOSCollector
    from canary.collectors.clock import CollectionClock
    import canary.collectors.ios as module

    plan = CapturePlan(
        device=DeviceInfo(device_id="test-ios", name="iPhone"),
        app=AppInfo(app_id="com.demo.app", name="Demo"),
        target=ProcessTarget(pid=123, process_name="com.demo.app"),
        definitions=ios_definitions(["network"]),
    )
    collector = IOSCollector(plan, FakeIOSAdapter(), Settings.from_env(tmp_path))
    collector.clock = CollectionClock(start_monotonic_ns=0)
    now = [1_000_000_000]
    monkeypatch.setattr(module.time, "monotonic_ns", lambda: now[0])
    await collector._emit_metric("app_network_kbps", 10, "KB/s", {})
    now[0] = 2_000_000_000
    await collector._emit_metric("app_network_kbps", 10, "KB/s", {})
    now[0] = 3_000_000_000
    await collector._state("network", "gap", "lost")
    now[0] = 13_000_000_000
    await collector._emit_metric("app_network_kbps", 20, "KB/s", {})
    samples = [e for e in list(collector.queue._queue) if isinstance(e, CollectionSample)]
    assert [s.window_sec for s in samples] == [0, 1, 0]
    assert samples[-1].source_epoch > samples[0].source_epoch


@pytest.mark.asyncio
async def test_ios_stop_flushes_energy_without_waiting_for_full_queue(tmp_path):
    from canary.collectors.ios import IOSCollector

    plan = CapturePlan(
        device=DeviceInfo(device_id="test-ios", name="iPhone"),
        app=AppInfo(app_id="com.demo.app", name="Demo"),
        target=ProcessTarget(pid=123, process_name="com.demo.app"),
        definitions=ios_definitions(["energy"]),
    )
    collector = IOSCollector(plan, FakeIOSAdapter(), Settings.from_env(tmp_path))
    await collector._record_app_energy_sample(3, "gauge", {}, "energy")
    for i in range(collector.queue.maxsize):
        collector.queue.put_nowait(i)
    async with asyncio.timeout(0.2):
        await collector.stop()
    assert collector._terminal[-1].value == 3
    assert collector._cleanup_complete.is_set()
