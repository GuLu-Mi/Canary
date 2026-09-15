import asyncio
import pytest
from canary.schemas import CapturePlan, DeviceInfo, AppInfo, ProcessTarget
from canary.adapters.android import android_definitions
from canary.adapters.adb import CompletedAdbCommand


SNAPSHOT_SECTIONS = (
    "boot_id",
    "process_stat_before",
    "process_status",
    "uptime_before",
    "total_stat_before",
    "process_stat_after",
    "total_stat_after",
    "uptime_after",
)


def proc_stat(*, ticks, pid=12, starttime=99, name="app"):
    fields = ["S"] + ["0"] * 19
    fields[11] = str(ticks)
    fields[19] = str(starttime)
    return f"{pid} ({name}) " + " ".join(fields)


def snapshot_output(
    *,
    process_ticks,
    total_midpoint,
    uptime_midpoint,
    process_span=1,
    total_span=20,
    uptime_span=0.02,
    boot_id="boot-1",
    pid=12,
    starttime=99,
    uid=10001,
    rss_kib=153600,
    overrides=None,
):
    bodies = {
        "boot_id": (0, boot_id),
        "process_stat_before": (
            0,
            proc_stat(ticks=process_ticks - process_span, pid=pid, starttime=starttime, name="app (worker)"),
        ),
        "process_status": (0, f"Uid:\t{uid}\t{uid}\nVmRSS:\t{rss_kib} kB"),
        "uptime_before": (0, f"{uptime_midpoint - uptime_span / 2:.3f} 0.00"),
        "total_stat_before": (0, f"cpu {total_midpoint - total_span // 2} 0 0 0 0 0 0 0"),
        "process_stat_after": (
            0,
            proc_stat(ticks=process_ticks, pid=pid, starttime=starttime, name="app (worker)"),
        ),
        "total_stat_after": (0, f"cpu {total_midpoint + total_span // 2} 0 0 0 0 0 0 0"),
        "uptime_after": (0, f"{uptime_midpoint + uptime_span / 2:.3f} 0.00"),
    }
    bodies.update(overrides or {})
    return "".join(
        f"__CANARY_SECTION_BEGIN__ {name}\n{bodies[name][1]}\n"
        f"__CANARY_SECTION_RC__ {name} {bodies[name][0]}\n"
        f"__CANARY_SECTION_END__ {name}\n"
        for name in SNAPSHOT_SECTIONS
    )


class SnapshotAdb:
    def __init__(self, *outputs, durations=None):
        self.outputs = list(outputs)
        self.durations = list(durations or [0.001] * len(outputs))
        self.calls = []

    async def shell(self, serial, args, **kwargs):
        self.calls.append((serial, args, kwargs))
        return CompletedAdbCommand(
            self.outputs.pop(0),
            "",
            0,
            self.durations.pop(0),
        )


def cpu_rss_plan(*metrics, cpu_interval_ms=1000):
    definitions = android_definitions()
    return CapturePlan(
        device=DeviceInfo(device_id="android:test", platform="android", name="Test", state="ready"),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001, user_id=0),
        target=ProcessTarget(pid=12, starttime=99, uid=10001, process_name="com.example.app", is_main=True),
        definitions=[definitions[name] for name in metrics],
        intervals_ms={"cpu": cpu_interval_ms, "memory": 1000},
        warnings=[],
    )


def queued(collector, *, kind=None, metric_id=None, reason=None):
    result = list(collector._queue._queue)
    if kind is not None:
        result = [event for event in result if event.kind == kind]
    if metric_id is not None:
        result = [
            event
            for event in result
            if getattr(event, "metric_id", None) == metric_id
            or metric_id in getattr(event, "metric_ids", ())
        ]
    if reason is not None:
        result = [event for event in result if event.reason == reason]
    return result


@pytest.mark.asyncio
async def test_cpu_uses_device_midpoints_and_host_shell_midpoint_for_display(monkeypatch):
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5),
    )
    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial"
    )
    collector.clock.start_monotonic_ns = 0
    collector._collecting.update(("android_cpu_usage", "android_rss_mib"))
    host_times = iter((1_000_000_000, 1_200_000_000, 10_000_000_000, 12_000_000_000))
    monkeypatch.setattr("canary.collectors.android.time.monotonic_ns", lambda: next(host_times))

    await collector._proc()
    await collector._proc()

    sample = queued(collector, kind="sample", metric_id="android_cpu_usage")[0]
    assert sample.value == pytest.approx(12.5)
    assert sample.window_sec == pytest.approx(1.4)
    assert sample.elapsed_sec == pytest.approx(11.0)
    assert sample.metadata["command_duration_sec"] == pytest.approx(2.0)
    assert sample.metadata["process_ticks"] == 250
    assert sample.metadata["boot_id"] == "boot-1"
    rss_samples = queued(collector, kind="sample", metric_id="android_rss_mib")
    assert [sample.elapsed_sec for sample in rss_samples] == pytest.approx([1.1, 11.0])
    assert len(adb.calls) == 2
    assert all(call[1][:2] == ["sh", "-c"] for call in adb.calls)
    assert all(call[2] == {"timeout_sec": 4, "max_bytes": 256 * 1024} for call in adb.calls)


@pytest.mark.asyncio
async def test_cpu_keeps_a_valid_zero_interval():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=110, total_midpoint=2200, uptime_midpoint=1.5),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="sample", metric_id="android_cpu_usage")[0].value == 0


@pytest.mark.asyncio
async def test_cpu_permission_failure_still_publishes_rss():
    from canary.collectors.android import AndroidCollector

    denied = (1, "cat: /proc/stat: Permission denied")
    adb = SnapshotAdb(
        snapshot_output(
            process_ticks=110,
            total_midpoint=1080,
            uptime_midpoint=0.1,
            overrides={"total_stat_before": denied, "total_stat_after": denied},
        )
    )
    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial"
    )
    await collector._proc()

    assert queued(collector, kind="sample", metric_id="android_rss_mib")[0].value == 150
    assert queued(collector, kind="state", metric_id="android_cpu_usage")[-1].state == "gap"
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_cpu_permission_recovery_establishes_a_new_baseline_then_resumes():
    from canary.collectors.android import AndroidCollector

    denied = (1, "cat: /proc/stat: Permission denied")
    adb = SnapshotAdb(
        snapshot_output(process_ticks=100, total_midpoint=1000, uptime_midpoint=1),
        snapshot_output(process_ticks=110, total_midpoint=1800, uptime_midpoint=2,
                        overrides={"total_stat_before": denied, "total_stat_after": denied}),
        snapshot_output(process_ticks=200, total_midpoint=2600, uptime_midpoint=3),
        snapshot_output(process_ticks=208, total_midpoint=3400, uptime_midpoint=4),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial")
    for _ in range(3):
        await collector._proc()
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")
    await collector._proc()
    samples = queued(collector, kind="sample", metric_id="android_cpu_usage")
    assert len(samples) == 1
    assert samples[0].value == 1 and samples[0].window_sec == 1
    assert samples[0].source_epoch == 1
    assert len(queued(collector, kind="sample", metric_id="android_rss_mib")) == 4


@pytest.mark.asyncio
async def test_malformed_process_identity_reports_gap_without_claiming_exit():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(snapshot_output(
        process_ticks=100, total_midpoint=1000, uptime_midpoint=1,
        overrides={"process_stat_before": (0, "malformed stat response")},
    ))
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial")
    with pytest.raises(ValueError):
        await collector._proc()
    states = queued(collector, kind="state")
    assert states and all(e.state == "gap" for e in states)
    assert not any("已退出" in (e.reason or "") for e in states)


@pytest.mark.asyncio
async def test_in_device_snapshot_delay_creates_cpu_gap_but_keeps_rss():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(
            process_ticks=110,
            total_midpoint=1080,
            uptime_midpoint=0.2,
            uptime_span=0.14,
        )
    )
    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial"
    )
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_snapshot_skew")
    assert queued(collector, kind="sample", metric_id="android_rss_mib")
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")
    assert collector._cpu_previous is None


@pytest.mark.asyncio
async def test_ninety_ms_snapshot_plus_quantization_budget_exceeds_default_skew_limit():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(
            process_ticks=110,
            total_midpoint=1080,
            uptime_midpoint=0.2,
            uptime_span=0.09,
        )
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_snapshot_skew")
    assert collector._cpu_previous is None


@pytest.mark.asyncio
async def test_equal_uptime_reads_within_each_snapshot_are_allowed():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1, uptime_span=0),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, uptime_span=0),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="sample", metric_id="android_cpu_usage")[0].value == pytest.approx(12.5)


@pytest.mark.asyncio
async def test_counter_uncertainty_over_five_percent_rebuilds_cpu_baseline():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1, total_span=80),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, total_span=80),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    previous = collector._cpu_previous
    await collector._proc()

    assert collector._cpu_previous is not None and collector._cpu_previous is not previous
    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_counter_uncertainty")
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_exact_five_percent_counter_uncertainty_remains_comparable():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1, total_span=56),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, total_span=56),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="sample", metric_id="android_cpu_usage")[0].value == pytest.approx(12.5)


@pytest.mark.asyncio
async def test_same_snapshot_total_counter_rollback_drops_cpu_baseline():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(
            process_ticks=110,
            total_midpoint=1080,
            uptime_midpoint=0.1,
            overrides={
                "total_stat_before": (0, "cpu 1090 0 0 0 0 0 0 0"),
                "total_stat_after": (0, "cpu 1070 0 0 0 0 0 0 0"),
            },
        )
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_counter_reset")
    assert collector._cpu_previous is None
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
@pytest.mark.parametrize("second_uptime", (0.1, 0.09), ids=("duplicate", "rollback"))
async def test_non_increasing_device_uptime_drops_cpu_window(second_uptime):
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=second_uptime),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_uptime_not_increasing")
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_cpu_window_over_three_intervals_and_five_seconds_is_stale():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=5.11),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    first = collector._cpu_previous
    await collector._proc()

    gaps = queued(collector, kind="state", metric_id="android_cpu_usage", reason="cpu_window_stale")
    assert gaps and gaps[-1].source_epoch == 1
    assert collector._cpu_previous is not None and collector._cpu_previous is not first
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_boot_id_change_drops_cpu_window_and_advances_epoch():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, boot_id="boot-2"),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    gaps = queued(collector, kind="state", metric_id="android_cpu_usage", reason="device_rebooted")
    assert gaps and gaps[-1].source_epoch == 1
    assert collector._source_epochs["android_cpu_usage"] == 1
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "changes",
    (
        {"starttime": 100},
        {"uid": 10002},
        {"pid": 13},
        {"overrides": {"process_stat_after": (1, "No such file or directory")}},
    ),
    ids=("starttime", "uid", "pid", "target_disappeared"),
)
async def test_process_identity_failure_never_publishes_cpu(changes):
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1, **changes)
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")

    with pytest.raises(ValueError, match="[Ii]dentity|exited"):
        await collector._proc()
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_process_delta_over_whole_device_delta_drops_cpu_window():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=1310, total_midpoint=2200, uptime_midpoint=1.5),
    )
    collector = AndroidCollector(cpu_rss_plan("android_cpu_usage"), adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="invalid_cpu_window")
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_cross_snapshot_starttime_change_does_not_bridge_when_target_starttime_unknown():
    from canary.collectors.android import AndroidCollector

    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1, starttime=99),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, starttime=100),
    )
    plan = cpu_rss_plan("android_cpu_usage")
    plan.target = plan.target.model_copy(update={"starttime": None})
    collector = AndroidCollector(plan, adb, "serial")
    await collector._proc()
    await collector._proc()

    assert queued(collector, kind="state", metric_id="android_cpu_usage", reason="process_identity_changed")
    assert collector._cpu_previous.process_after.starttime == 100
    assert not queued(collector, kind="sample", metric_id="android_cpu_usage")


@pytest.mark.asyncio
async def test_transport_failure_is_not_reported_as_target_loss():
    from canary.collectors.android import AndroidCollector

    class OfflineAdb:
        async def shell(self, serial, args, **kwargs):
            return CompletedAdbCommand("", "device offline", 0, 0.01)

    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), OfflineAdb(), "serial"
    )

    with pytest.raises(RuntimeError, match="device offline"):
        await collector._proc()
    assert not [
        event
        for event in queued(collector, kind="state")
        if event.state == "waiting_target"
    ]


@pytest.mark.asyncio
async def test_periodic_protocol_error_advances_cpu_epoch_before_recovery(monkeypatch):
    from canary.collectors.android import AndroidCollector

    async def no_sleep(_delay):
        return None

    monkeypatch.setattr("canary.collectors.android.asyncio.sleep", no_sleep)
    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        "truncated snapshot",
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5),
        snapshot_output(process_ticks=390, total_midpoint=3320, uptime_midpoint=2.9),
    )
    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial"
    )
    attempts = 0

    async def sample_then_stop():
        nonlocal attempts
        attempts += 1
        await collector._proc()
        if attempts == 4:
            collector._stopped = True

    await collector._periodic(
        {"android_cpu_usage", "android_rss_mib"},
        0,
        sample_then_stop,
        emit_starting=False,
    )

    cpu_samples = queued(collector, kind="sample", metric_id="android_cpu_usage")
    assert len(cpu_samples) == 1 and cpu_samples[0].source_epoch == 1
    assert collector._source_epochs["android_cpu_usage"] == 1
    assert collector._source_epochs["android_rss_mib"] == 0


@pytest.mark.asyncio
async def test_periodic_does_not_double_advance_target_identity_epoch(monkeypatch):
    from canary.collectors.android import AndroidCollector

    async def no_sleep(_delay):
        return None

    monkeypatch.setattr("canary.collectors.android.asyncio.sleep", no_sleep)
    adb = SnapshotAdb(
        snapshot_output(process_ticks=110, total_midpoint=1080, uptime_midpoint=0.1),
        snapshot_output(process_ticks=250, total_midpoint=2200, uptime_midpoint=1.5, uid=10002),
    )
    collector = AndroidCollector(
        cpu_rss_plan("android_cpu_usage", "android_rss_mib"), adb, "serial"
    )
    attempts = 0

    async def lose_target_then_stop():
        nonlocal attempts
        attempts += 1
        if attempts == 3:
            collector._stopped = True
            return
        await collector._proc()

    await collector._periodic(
        {"android_cpu_usage", "android_rss_mib"},
        0,
        lose_target_then_stop,
        emit_starting=False,
    )

    assert collector._source_epochs["android_cpu_usage"] == 1
    assert collector._source_epochs["android_rss_mib"] == 0


def test_collector_samples_and_cleanup_with_pss_failure():
    from canary.collectors.android import AndroidCollector

    class Adb:
        count = 0

        async def shell(self, serial, args, **kw):
            if args[:2] == ["sh", "-c"]:
                self.count += 1
                text = snapshot_output(
                    process_ticks=self.count * 100,
                    total_midpoint=self.count * 800,
                    uptime_midpoint=self.count * 0.01,
                )
            elif args[-1].endswith("/stat"):
                f = ["S"] + ["0"] * 19
                f[11] = str(self.count * 100)
                f[19] = "99"
                text = "12 (app) " + " ".join(f)
            elif args[-1].endswith("/status"):
                text = "Uid: 10001\nVmRSS: 153600 kB\n"
            else:
                raise RuntimeError("PSS unavailable")
            return CompletedAdbCommand(text, "", 0, 0.001)

    d = android_definitions()
    plan = CapturePlan(
        device=DeviceInfo(device_id="android:test", platform="android", name="Test", state="ready"),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001, user_id=0),
        target=ProcessTarget(
            pid=12,
            starttime=99,
            uid=10001,
            process_name="com.example.app",
            is_main=True,
        ),
        definitions=[d[x] for x in ["android_cpu_usage", "android_rss_mib", "android_pss_mib"]],
        intervals_ms={"cpu": 1000, "memory": 1000, "pss": 10},
        warnings=[],
    )

    async def run():
        c = AndroidCollector(plan, Adb(), "serial")
        events = []
        async with asyncio.timeout(2):
            async for event in c.events():
                events.append(event)
                if any(e.kind == "sample" and e.metric_id == "android_cpu_usage" for e in events):
                    await c.stop()
                    break
        assert all(t.done() for t in c._tasks)
        assert any(e.kind == "sample" and e.metric_id == "android_rss_mib" and e.value == 150 for e in events)
        assert any(e.kind == "state" and "android_pss_mib" in e.metric_ids for e in events)
        assert not any(e.kind == "sample" and e.metric_id == "android_pss_mib" for e in events)

    asyncio.run(run())


def test_proc_rejects_uid_change_without_samples():
    from canary.collectors.android import AndroidCollector

    class Adb:
        async def shell(self, serial, args, **kw):
            text = snapshot_output(
                process_ticks=10,
                total_midpoint=800,
                uptime_midpoint=1,
                uid=99999,
            )
            return CompletedAdbCommand(text, "", 0, 0)

    plan = CapturePlan(
        device=DeviceInfo(device_id="test", platform="android", name="Test", state="ready"),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001),
        target=ProcessTarget(
            pid=12,
            starttime=99,
            uid=10001,
            process_name="com.example.app",
            is_main=True,
        ),
        definitions=[android_definitions()["android_rss_mib"]],
        intervals_ms={},
        warnings=[],
    )

    async def run():
        import pytest

        c = AndroidCollector(plan, Adb(), "serial")
        with pytest.raises(ValueError):
            await c._proc()
        assert not any(e.kind == "sample" for e in list(c._queue._queue))

    asyncio.run(run())


def test_pss_only_capture_recovers_same_named_process():
    from canary.collectors.android import AndroidCollector

    class Adb:
        async def shell(self, serial, args, **kw):
            if "/12/" in args[-1]:
                raise RuntimeError("No such file or directory")
            if args[0] == "dumpsys":
                text = "TOTAL PSS: 1024"
            else:
                f = ["S"] + ["0"] * 19
                f[19] = "100"
                text = "13 (app) " + " ".join(f)
            return CompletedAdbCommand(text, "", 0, 0)

    original = ProcessTarget(
        pid=12,
        starttime=99,
        uid=10001,
        process_name="com.example.app:worker",
        is_main=False,
    )
    replacement = original.model_copy(update={"pid": 13, "starttime": 100})
    plan = CapturePlan(
        device=DeviceInfo(device_id="test", platform="android", name="Test", state="ready"),
        app=AppInfo(app_id="com.example.app", name="App", uid=10001),
        target=original,
        definitions=[android_definitions("selected_process")["android_pss_mib"]],
        intervals_ms={"pss": 10},
        warnings=[],
    )

    async def resolve():
        return replacement

    async def run():
        collector = AndroidCollector(plan, Adb(), "serial", resolve_target=resolve)
        async with asyncio.timeout(1.8):
            async for event in collector.events():
                if event.kind == "sample":
                    assert event.value == 1 and event.metadata["pid"] == 13 and event.source_epoch == 1
                    await collector.stop()
                    break

    asyncio.run(run())
