import asyncio
from types import SimpleNamespace

import pytest

from canary.adapters.adb import CompletedAdbCommand
from canary.adapters.android import AndroidProvider
from canary.schemas import AppInfo, AppListResponse, DeviceInfo, ProcessTarget


def test_discovery_preserves_unauthorized_and_opaque_identity():
    from canary.adapters.android import AndroidProvider
    from canary.adapters.adb import CompletedAdbCommand

    class Adb:
        path = "adb"

        async def run(self, serial, args, **kw):
            return CompletedAdbCommand(
                "List of devices attached\nhost:5555 unauthorized usb:1\nabc offline\n",
                "",
                0,
                0,
            )

        async def shell(self, *args, **kw):
            raise AssertionError("Unauthorized device must not be queried")

    p = AndroidProvider(SimpleNamespace(adb_path=None, aapt2_path=None), Adb())
    devices = asyncio.run(p.list_devices())
    assert [d.state for d in devices] == ["unauthorized", "offline"]
    assert all("host:5555" not in d.device_id for d in devices)


def test_screen_fps_definition_does_not_reuse_application_frame_semantics():
    from canary.adapters.android import android_definitions

    defs = android_definitions("main_process")
    assert defs["android_cpu_usage"].normalization == "whole_device_percent"
    fps = [d.model_dump() for d in defs.values() if d.group == "fps"]
    assert fps == [{
        "metric_id": "android_screen_fps", "group": "fps", "label": "屏幕帧率", "unit": "FPS",
        "scope": "device", "source": "android.surfaceflinger.frametimeline", "semantics_version": 1,
        "normalization": "presented_display_frames_per_second", "aggregation": "rate", "order": 40,
    }]


def test_discover_returns_contract_list_and_uuid_identity():
    from canary.adapters.android import AndroidProvider
    from canary.adapters.adb import CompletedAdbCommand
    from canary.metric_catalog import device_id_for

    class Adb:
        path = "adb"

        async def run(self, *args, **kw):
            return CompletedAdbCommand("fake offline\n", "", 0, 0)

    p = AndroidProvider(SimpleNamespace(adb_path=None, aapt2_path=None), Adb())
    devices = asyncio.run(p.discover())
    assert isinstance(devices, list)
    assert devices[0].device_id == device_id_for("android", "fake")


class CapabilityAdb:
    path = "adb"

    def __init__(self, query="name: android.surfaceflinger.frametimeline", returncode=0):
        self.query = query
        self.returncode = returncode
        self.commands = []

    async def shell(self, serial, args, **kwargs):
        self.commands.append(args)
        if args == ["perfetto", "--query"]:
            return CompletedAdbCommand(self.query, "", self.returncode, 0)
        if args == ["cat", "/proc/stat"]:
            text = "cpu  100 10 30 400 0 0 0 0"
        elif args == ["cat", "/proc/12/status"]:
            text = "VmRSS: 2048 kB"
        elif args == ["dumpsys", "meminfo", "--local", "-s", "12"]:
            text = "TOTAL PSS: 4096"
        elif args[:2] in (["dumpsys", "window"], ["dumpsys", "SurfaceFlinger"], ["dumpsys", "gfxinfo"]):
            pytest.fail("Screen FPS must not inspect app windows, layers or HWUI")
        else:
            text = "source unavailable"
        return CompletedAdbCommand(text, "", 0, 0)


class CapabilityProvider(AndroidProvider):
    async def list_apps(self, device):
        return AppListResponse(apps=[AppInfo(app_id="com.example.app", name="App", uid=10001, user_id=0)], user_id=0)

    async def processes(self, device, app):
        return self.targets


@pytest.mark.asyncio
@pytest.mark.parametrize("api_level,running,query,returncode,want", [
    (31, False, "name: android.surfaceflinger.frametimeline", 0, "available"),
    (36, True, "name: android.surfaceflinger.frametimeline", 0, "available"),
    (31, False, "name: linux.ftrace", 0, "unsupported"),
    (36, True, "name: android.surfaceflinger.frametimeline", 1, "unsupported"),
    (29, True, "name: android.surfaceflinger.frametimeline", 0, "unsupported"),
    (30, True, "name: android.surfaceflinger.frametimeline", 0, "unsupported"),
])
async def test_screen_fps_capability_depends_only_on_api_and_perfetto_source(api_level, running, query, returncode, want):
    adb = CapabilityAdb(query, returncode)
    provider = CapabilityProvider(SimpleNamespace(adb_path=None, aapt2_path=None), adb)
    provider._serials = {"device": "fake"}
    provider.targets = [ProcessTarget(pid=12, process_name="com.example.app", uid=10001)] if running else []
    device = DeviceInfo(device_id="device", platform="android", name="Phone", api_level=api_level)
    response = await provider.capabilities(device, "com.example.app")
    fps = [cap for cap in response.capabilities if cap.group == "fps"]
    assert len(fps) == 1
    assert fps[0].state == want
    assert [d.metric_id for d in fps[0].definitions] == ["android_screen_fps"]
    assert "layers" not in response.model_dump()
    if api_level < 31:
        assert "31" in fps[0].message
        assert ["perfetto", "--query"] not in adb.commands
    else:
        assert adb.commands.count(["perfetto", "--query"]) == 1
    if running:
        assert all(cap.state == "available" for cap in response.capabilities if cap.group in {"cpu", "memory"})


@pytest.mark.asyncio
async def test_process_discovery_failure_does_not_hide_screen_fps_capability():
    class UnreadableProcesses(CapabilityProvider):
        async def processes(self, device, app):
            raise RuntimeError("Process list unavailable")

    provider = UnreadableProcesses(SimpleNamespace(adb_path=None, aapt2_path=None), CapabilityAdb())
    provider._serials = {"device": "fake"}
    response = await provider.capabilities(DeviceInfo(device_id="device", platform="android", name="Phone", api_level=31), "com.example.app")
    assert next(cap.state for cap in response.capabilities if cap.group == "fps") == "available"


@pytest.mark.asyncio
async def test_missing_perfetto_command_does_not_hide_other_capabilities():
    class MissingPerfetto(CapabilityAdb):
        async def shell(self, serial, args, **kwargs):
            if args == ["perfetto", "--query"]:
                raise FileNotFoundError("perfetto")
            return await super().shell(serial, args, **kwargs)

    provider = CapabilityProvider(SimpleNamespace(adb_path=None, aapt2_path=None), MissingPerfetto())
    provider._serials = {"device": "fake"}
    provider.targets = [ProcessTarget(pid=12, process_name="com.example.app", uid=10001)]
    response = await provider.capabilities(DeviceInfo(device_id="device", platform="android", name="Phone", api_level=31), "com.example.app")
    assert next(cap.state for cap in response.capabilities if cap.group == "fps") == "unsupported"
    assert next(cap.state for cap in response.capabilities if cap.group == "cpu") == "available"
