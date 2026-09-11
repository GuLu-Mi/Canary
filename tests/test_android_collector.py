import asyncio
from canary.schemas import CapturePlan, DeviceInfo, AppInfo, ProcessTarget
from canary.adapters.android import android_definitions
from canary.adapters.adb import CompletedAdbCommand


def test_collector_samples_and_cleanup_with_pss_failure():
    from canary.collectors.android import AndroidCollector

    class Adb:
        count = 0

        async def shell(self, serial, args, **kw):
            if args == ["cat", "/proc/stat"]:
                self.count += 1
                text = f"cpu {self.count*800} 0 0 0 0 0 0 0"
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
        intervals_ms={"cpu": 10, "memory": 10, "pss": 10},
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
            if args[-1] == "/proc/stat":
                text = "cpu 800 0 0 0 0 0 0 0"
            elif args[-1].endswith("/status"):
                text = "Uid: 99999\nVmRSS: 153600 kB"
            else:
                f = ["S"] + ["0"] * 19
                f[19] = "99"
                text = "12 (app) " + " ".join(f)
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
