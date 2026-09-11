from types import SimpleNamespace
import asyncio

import pytest

from canary.adapters.adb import CompletedAdbCommand
from canary.adapters.android import AndroidProvider, android_definitions
from canary.collectors.android import AndroidCollector
from canary.schemas import AppInfo, AppListResponse, CapturePlan, CaptureRequest, DeviceInfo, ProcessTarget


class SimpleProvider(AndroidProvider):
    def __init__(self):
        self.settings = SimpleNamespace()
        self.device = DeviceInfo(device_id="android", platform="android", name="Phone", api_level=36)
        self.app = AppInfo(app_id="com.example.app", name="Example", uid=10001, user_id=0)
        self._devices = {"android": self.device}

    async def list_apps(self, device):
        return AppListResponse(apps=[self.app], user_id=0)

    async def capabilities(self, *args, **kwargs):
        raise AssertionError("Starting capture must not probe metric support")

    async def app_metadata(self, *args, **kwargs):
        raise AssertionError("Starting capture must not wait for APK name extraction")

    async def processes(self, device, app):
        return []

    async def _validate_app_identity(self, device, app):
        pass


@pytest.mark.asyncio
async def test_capture_accepts_selected_metrics_without_support_probe_or_running_app():
    provider = SimpleProvider()
    plan = await provider.preflight(
        CaptureRequest(device_id="android", app_id=provider.app.app_id, groups=["cpu", "memory", "fps", "network"])
    )
    assert {d.group for d in plan.definitions} == {"cpu", "memory", "fps", "network"}
    assert plan.app.name == "Example"
    assert plan.target.pid == 0
    assert [d.metric_id for d in plan.definitions if d.group == "fps"] == ["android_screen_fps"]
    assert plan.intervals_ms["fps"] == 1000
    assert not {"layer_id", "auto_fps_target"} & plan.model_dump().keys()


@pytest.mark.asyncio
async def test_preflight_does_not_probe_screen_fps_even_on_older_android():
    provider = SimpleProvider()
    provider.device.api_level = 30
    plan = await provider.preflight(CaptureRequest(device_id="android", app_id=provider.app.app_id, groups=["fps"]))
    assert plan.definitions[0].metric_id == "android_screen_fps"
    assert plan.target.pid == 0


@pytest.mark.parametrize("old_option", [{"layer_id": "app/.Main#1"}, {"source_choices": {"fps": "android.gfxinfo"}}])
def test_capture_request_rejects_removed_application_frame_options(old_option):
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="Extra inputs"):
        CaptureRequest(device_id="android", app_id="com.example.app", groups=["fps"], **old_option)


@pytest.mark.asyncio
async def test_network_unavailable_reports_reason_without_publishing_zero():
    class Adb:
        async def shell(self, serial, args, **kwargs):
            return CompletedAdbCommand("boot" if args[0] == "cat" else "source unavailable", "", 0, 0)

    definitions = android_definitions(network_source="android.uid_counters")
    plan = CapturePlan(
        device=DeviceInfo(device_id="android", platform="android", name="Phone"),
        app=AppInfo(app_id="com.example.app", name="Example", uid=10001),
        target=ProcessTarget(pid=12, process_name="com.example.app", uid=10001),
        definitions=[d for d in definitions.values() if d.group == "network"],
    )
    collector = AndroidCollector(plan, Adb(), "serial")
    await collector._network()
    events = list(collector._queue._queue)
    assert any(e.kind == "state" and "网络" in (e.reason or "") for e in events)
    assert not any(e.kind == "sample" for e in events)


@pytest.mark.asyncio
async def test_process_recovery_does_not_erase_shared_uid_network_reason():
    definitions = android_definitions(shared=True)
    target = ProcessTarget(pid=12, process_name="com.example.app", uid=10001)
    plan = CapturePlan(
        device=DeviceInfo(device_id="android", platform="android", name="Phone"),
        app=AppInfo(app_id="com.example.app", name="Example", uid=10001),
        target=target,
        definitions=[definitions["android_rss_mib"], definitions["android_uid_total_kibps"]],
        unavailable_metrics={"android_uid_total_kibps": "共用网络统计，无法单独获取当前应用的网络数据"},
    )

    async def replacement():
        return target.model_copy(update={"pid": 13})

    collector = AndroidCollector(plan, None, "serial", resolve_target=replacement)
    await collector._state(["android_uid_total_kibps"], "unsupported", plan.unavailable_metrics["android_uid_total_kibps"])
    await collector._refresh_target({"android_rss_mib"})
    network_events = [event for event in collector._queue._queue if "android_uid_total_kibps" in event.metric_ids]
    assert len(network_events) == 1 and network_events[0].state == "unsupported"


@pytest.mark.asyncio
async def test_identity_guard_survives_network_worker_becoming_unavailable():
    async def changed():
        raise ValueError("采集目标身份已改变：Android 用户已切换")

    async def denied_network():
        raise PermissionError("Permission denied")

    plan = CapturePlan(
        device=DeviceInfo(device_id="android", platform="android", name="Phone"),
        app=AppInfo(app_id="com.example.app", name="Example", uid=10001),
        target=ProcessTarget(pid=12, process_name="com.example.app", uid=10001),
        definitions=[android_definitions()["android_uid_total_kibps"]],
    )
    collector = AndroidCollector(plan, None, "serial", validate_identity=changed)
    collector._network = denied_network
    with pytest.raises(ValueError, match="用户已切换"):
        async with asyncio.timeout(0.5):
            async for event in collector.events():
                assert event.kind != "sample"
