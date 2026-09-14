import asyncio

import pytest

from canary.adapters.adb import CompletedAdbCommand
from canary.adapters.android import android_definitions
from canary.collectors.android import AndroidCollector
from canary.schemas import AppInfo, CapturePlan, DeviceInfo, ProcessTarget


def plan_for(*metrics):
    return CapturePlan(
        device=DeviceInfo(device_id="android", platform="android", name="phone"),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001, user_id=0),
        target=ProcessTarget(pid=12, starttime=99, uid=10001, process_name="com.example.app"),
        definitions=[android_definitions()[name] for name in metrics],
    )


def process_stat(starttime=99):
    fields = ["S"] + ["0"] * 19
    fields[19] = str(starttime)
    return "12 (app) " + " ".join(fields)


def cpu_denied_snapshot():
    sections = (
        ("boot_id", 0, "boot-1"),
        ("process_stat_before", 0, process_stat()),
        ("process_status", 0, "Uid: 10001\nVmRSS: 153600 kB"),
        ("uptime_before", 0, "1.00 0.00"),
        ("total_stat_before", 1, "cat: /proc/stat: Permission denied"),
        ("process_stat_after", 0, process_stat()),
        ("total_stat_after", 1, "cat: /proc/stat: Permission denied"),
        ("uptime_after", 0, "1.01 0.00"),
    )
    return "".join(
        f"__CANARY_SECTION_BEGIN__ {name}\n{body}\n"
        f"__CANARY_SECTION_RC__ {name} {rc}\n"
        f"__CANARY_SECTION_END__ {name}\n"
        for name, rc, body in sections
    )


@pytest.mark.asyncio
async def test_rss_only_does_not_require_global_cpu_permission():
    class Adb:
        async def shell(self, serial, args, **kw):
            return CompletedAdbCommand(cpu_denied_snapshot(), "", 0, 0)

    collector = AndroidCollector(plan_for("android_rss_mib"), Adb(), "serial")
    await collector._proc()
    events = list(collector._queue._queue)
    assert any(e.kind == "sample" and e.value == 150 for e in events)


@pytest.mark.asyncio
async def test_pss_pid_reuse_enters_recovery_instead_of_silent_loop():
    class Adb:
        async def shell(self, serial, args, **kw):
            return CompletedAdbCommand("TOTAL PSS: 1024" if args[0] == "dumpsys" else process_stat(100), "", 0, 0)

    collector = AndroidCollector(plan_for("android_pss_mib"), Adb(), "serial")
    with pytest.raises(ValueError, match="identity"):
        await collector._pss()


@pytest.mark.asyncio
async def test_preflight_rejects_user_switch_during_capability_probe(tmp_path):
    from canary.adapters.android import AndroidProvider
    from canary.schemas import CapabilityResponse, MetricCapability, AppListResponse, CaptureRequest
    from canary.settings import Settings

    plan = plan_for("android_cpu_usage")

    class Provider(AndroidProvider):
        async def capabilities(self, *args, **kwargs):
            return CapabilityResponse(
                device_id="android",
                app_id=plan.app.app_id,
                user_id=0,
                app=plan.app,
                capabilities=[MetricCapability(group="cpu", state="available", definitions=plan.definitions)],
                processes=[plan.target],
                checked_at="2026-09-11T00:00:00Z",
            )

        async def list_apps(self, device):
            return AppListResponse(apps=[plan.app.model_copy(update={"user_id": 10, "uid": 1010001})], user_id=10)

    provider = Provider(Settings.from_env(tmp_path))
    provider._devices = {"android": plan.device}
    with pytest.raises(ValueError, match="身份|user|identity"):
        await provider.preflight(CaptureRequest(device_id="android", app_id=plan.app.app_id, user_id=0, groups=["cpu"]))


@pytest.mark.asyncio
async def test_metadata_deadline_includes_waiting_for_label_lock(tmp_path):
    from canary.adapters.android_apps import AndroidAppCatalog
    from canary.settings import Settings
    from canary.schemas import AppListResponse

    class Catalog(AndroidAppCatalog):
        async def list_apps(self, device):
            return AppListResponse(apps=[AppInfo(app_id="com.example.app", name="app", uid=10001, user_id=0)], user_id=0)

    catalog = Catalog(Settings.from_env(tmp_path), None, lambda d: "serial")
    catalog.aapt2 = "test-aapt2"
    catalog.METADATA_TIMEOUT_SEC = 0.02
    await catalog._lock.acquire()
    try:
        async with asyncio.timeout(0.2):
            response = await catalog.metadata(plan_for("android_cpu_usage").device, "com.example.app", 0)
        assert response.state == "unavailable"
    finally:
        catalog._lock.release()


@pytest.mark.asyncio
async def test_cpu_permission_loss_does_not_disable_selected_rss():
    class Adb:
        async def shell(self, serial, args, **kw):
            return CompletedAdbCommand(cpu_denied_snapshot(), "", 0, 0)

    collector = AndroidCollector(plan_for("android_cpu_usage", "android_rss_mib"), Adb(), "serial")
    await collector._proc()
    assert any(e.kind == "sample" and e.metric_id == "android_rss_mib" for e in list(collector._queue._queue))


@pytest.mark.asyncio
async def test_network_reboot_discards_counter_window_even_when_bytes_increase():
    from canary.collectors.android_network import NETWORK_COMMANDS

    class Adb:
        boot = "first"
        rx = 1024

        async def shell(self, serial, args, **kw):
            if args[-1] == "/proc/sys/kernel/random/boot_id":
                text = self.boot
            else:
                text = f"mAppUidStatsMap:\nuid rxBytes rxPackets txBytes txPackets\n10001 {self.rx} 1 512 1"
            return CompletedAdbCommand(text, "", 0, 0)

    adb = Adb()
    collector = AndroidCollector(plan_for("android_uid_total_kibps"), adb, "serial")
    await collector._network()
    assert collector._network_previous[0] == (1024, 512)
    adb.boot = "second"
    adb.rx = 10240
    await collector._network()
    assert collector._epoch == 1
    assert not any(e.kind == "sample" for e in list(collector._queue._queue))


@pytest.mark.asyncio
async def test_network_identity_change_stops_without_publishing_deltas():
    async def changed():
        raise ValueError("采集目标身份已改变：应用已更新")

    collector = AndroidCollector(plan_for("android_uid_total_kibps"), None, "serial", validate_identity=changed)
    with pytest.raises(ValueError, match="身份"):
        async with asyncio.timeout(0.2):
            async for event in collector.events():
                assert event.kind != "sample"
    assert all(t.done() for t in collector._tasks)


@pytest.mark.asyncio
async def test_pss_only_recovers_reused_pid_with_new_starttime():
    class Adb:
        async def shell(self, serial, args, **kw):
            return CompletedAdbCommand("TOTAL PSS: 1024" if args[0] == "dumpsys" else process_stat(100), "", 0, 0)

    plan = plan_for("android_pss_mib")

    async def resolve():
        return plan.target.model_copy(update={"starttime": 100})

    collector = AndroidCollector(plan, Adb(), "serial", resolve_target=resolve)
    async with asyncio.timeout(1.8):
        async for event in collector.events():
            if event.kind == "sample":
                assert event.source_epoch == 1 and event.metadata["starttime"] == 100
                await collector.stop()
                break


@pytest.mark.asyncio
async def test_stop_with_full_queue_is_bounded_and_preserves_events():
    collector = AndroidCollector(plan_for("android_screen_fps"), None, "serial")
    for i in range(collector._queue.maxsize):
        collector._queue.put_nowait(i)
    async with asyncio.timeout(0.2):
        await collector.stop()
    assert collector._queue.qsize() == collector._queue.maxsize


@pytest.mark.asyncio
async def test_sampler_exception_survives_queue_backpressure():
    collector = AndroidCollector(plan_for("android_rss_mib"), None, "serial")
    for i in range(collector._queue.maxsize):
        collector._queue.put_nowait(i)

    async def failure():
        raise RuntimeError("sampler failed")

    task = asyncio.create_task(failure())
    await asyncio.gather(task, return_exceptions=True)
    collector._sampler_finished(task)
    assert str(collector._fatal) == "sampler failed"


@pytest.mark.asyncio
async def test_fatal_error_drains_accepted_samples_before_raising():
    from canary.schemas import CollectionSample

    collector = AndroidCollector(plan_for("android_rss_mib"), None, "serial")
    sample = CollectionSample(metric_id="android_rss_mib", value=12, ts="2026-09-11T00:00:00Z", elapsed_sec=0, window_sec=0)
    collector._queue.put_nowait(sample)
    collector._fatal = RuntimeError("failed")
    received = []
    with pytest.raises(RuntimeError, match="failed"):
        async for event in collector.events():
            received.append(event)
    assert sample in received and collector._queue.empty()


@pytest.mark.asyncio
async def test_concurrent_stop_callers_both_wait_for_sampler_cleanup():
    collector = AndroidCollector(plan_for("android_rss_mib"), None, "serial")
    entered = asyncio.Event()
    release = asyncio.Event()

    async def sampler():
        try:
            await asyncio.Event().wait()
        finally:
            entered.set()
            await release.wait()

    sampler_task = asyncio.create_task(sampler())
    collector._tasks = [sampler_task]
    await asyncio.sleep(0)
    first = asyncio.create_task(collector.stop())
    await entered.wait()
    second = asyncio.create_task(collector.stop())
    await asyncio.sleep(0)
    assert not first.done() and not second.done()
    release.set()
    await asyncio.gather(first, second)
    assert sampler_task.done()


@pytest.mark.asyncio
async def test_process_only_capture_still_checks_android_user_and_app_identity():
    async def changed():
        raise ValueError("采集目标身份已改变：Android 用户已切换")

    collector = AndroidCollector(plan_for("android_rss_mib"), None, "serial", validate_identity=changed)

    async def idle():
        await asyncio.Event().wait()

    collector._proc = idle
    with pytest.raises(ValueError, match="用户已切换"):
        async with asyncio.timeout(0.2):
            async for event in collector.events():
                assert event.kind != "sample"
    assert all(task.done() for task in collector._tasks)
