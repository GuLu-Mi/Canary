import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from canary.adapters.adb import CompletedAdbCommand
from canary.adapters.android import AndroidProvider
from canary.adapters.ios import IOSProvider
from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
from canary.schemas import DeviceInfo
from helpers import make_test_client, make_test_settings


@pytest.mark.parametrize("platform,expected", [("ios", "com.demo.shopping"), ("android", "com.example.canary")])
def test_detection_returns_selectable_app_without_creating_session(tmp_path, platform, expected):
    client, _ = make_test_client(tmp_path)
    with client:
        device = next(d for d in client.get("/api/devices").json()["devices"] if d["platform"] == platform)
        response = client.get(f"/api/devices/{device['device_id']}/foreground-app")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        data = response.json()
        assert data["status"] == "detected"
        assert data["app"]["app_id"] == expected
        assert data["device_id"] == device["device_id"]
        assert data["checked_at"]
        assert client.get("/api/sessions").json() == []


class ForegroundAdb:
    path = "adb"

    def __init__(self, activity, *, window="", current_user=0, home="com.vendor.home/.Home"):
        self.activity, self.window, self.current_user, self.home = activity, window, current_user, home

    async def shell(self, serial, args, **kwargs):
        assert serial == "test-serial"
        if args == ["dumpsys", "activity", "activities"]:
            text = self.activity
        elif args == ["dumpsys", "window"]:
            text = self.window
        elif args == ["am", "get-current-user"]:
            text = str(self.current_user)
        elif args[:3] == ["pm", "list", "packages"]:
            text = "package:com.example.reader uid:10042 versionCode:7\npackage:com.vendor.home uid:10043 versionCode:1"
        elif args[:3] == ["cmd", "package", "resolve-activity"]:
            text = self.home
        elif args[:1] == ["getprop"]:
            text = "en-US"
        else:
            raise AssertionError(f"Unexpected device operation: {args}")
        return CompletedAdbCommand(text, "", 0, 0)


def android(adb):
    provider = AndroidProvider(SimpleNamespace(adb_path=None, aapt2_path=None), adb)
    provider.catalog.aapt2 = None
    provider._serials["android-device"] = "test-serial"
    device = DeviceInfo(device_id="android-device", name="Android", platform="android", api_level=34)
    return provider, device


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["topResumedActivity=", "mResumedActivity:", "ResumedActivity:"])
async def test_android_uses_activity_owner_instead_of_keyboard_window(field):
    provider, device = android(ForegroundAdb(f"{field} ActivityRecord{{abc u0 com.example.reader/.Main t42}}\nmCurrentFocus=Window{{def u0 com.example.keyboard/.Ime}}"))
    app = await provider.foreground_app(device)
    assert (app.app_id, app.user_id, app.uid) == ("com.example.reader", 0, 10042)


@pytest.mark.asyncio
async def test_android_falls_back_to_focused_app_when_activity_format_is_unavailable():
    provider, device = android(ForegroundAdb("unrecognized", window="mFocusedApp=ActivityRecord{abc u0 com.example.reader/.Main t42}"))
    assert (await provider.foreground_app(device)).app_id == "com.example.reader"


@pytest.mark.asyncio
@pytest.mark.parametrize("activity,code", [
    ("topResumedActivity=ActivityRecord{a u0 com.example.reader/.Main t1}\nmKeyguardShowing=true", "device_locked"),
    ("topResumedActivity=ActivityRecord{a u0 com.vendor.home/.Home t1}", "home_screen"),
    ("topResumedActivity=ActivityRecord{a u10 com.example.reader/.Main t1}", "profile_not_supported"),
    ("topResumedActivity=ActivityRecord{a u0 com.example.reader/.Main t1}\ntopResumedActivity=ActivityRecord{b u0 com.other.app/.Main t2}", "multiple_foreground_apps"),
])
async def test_android_does_not_select_unsafe_or_ambiguous_target(activity, code):
    from canary.adapters.base import ForegroundAppError
    provider, device = android(ForegroundAdb(activity))
    with pytest.raises(ForegroundAppError) as error:
        await provider.foreground_app(device)
    assert error.value.reason_code == code


@pytest.mark.asyncio
async def test_ios_reads_explicit_foreground_and_queries_system_app_metadata(tmp_path):
    adapter = Pymobiledevice3CliAdapter(make_test_settings(tmp_path))
    device = DeviceInfo(device_id="iphone", name="iPhone", os_version="27.0")
    adapter._native_ids[device.device_id] = "native-iphone"

    async def run_json(command, **kwargs):
        if "proclist" in command:
            assert command[-2:] == ["--tunnel", "native-iphone"]
            return [
                {"pid": 12, "isApplication": True, "foregroundRunning": False, "bundleIdentifier": "com.other.background"},
                {"pid": 42, "isApplication": True, "foregroundRunning": True, "bundleIdentifier": "com.apple.mobilesafari"},
            ]
        assert "query" in command and "com.apple.mobilesafari" in command
        return {"com.apple.mobilesafari": {"CFBundleDisplayName": "Safari", "ApplicationType": "System"}}

    adapter._run_json = run_json
    provider = IOSProvider(adapter, adapter.settings)
    app = await provider.foreground_app(device)
    assert (app.app_id, app.name) == ("com.apple.mobilesafari", "com.apple.mobilesafari")
    adapter.list_apps = AsyncMock(return_value=[])
    await provider.list_apps(device)
    metadata = await provider.app_metadata(device, app.app_id)
    assert (metadata.app.name, metadata.app.app_type) == ("Safari", "System")


@pytest.mark.asyncio
async def test_ios_preflight_uses_detected_package_without_restarting_name_lookup(tmp_path):
    from canary.schemas import AppInfo, CaptureRequest

    device = DeviceInfo(device_id="iphone", name="iPhone", os_version="27.0")
    app = AppInfo(app_id="com.example.app", name="com.example.app", name_source="package_fallback")
    adapter = SimpleNamespace(
        get_foreground_app=AsyncMock(return_value=app),
        tunneld_running=AsyncMock(return_value=True),
        get_process_pid=AsyncMock(return_value=42),
        get_app_metadata=AsyncMock(side_effect=AssertionError("Preflight must not restart optional name lookup")),
    )
    provider = IOSProvider(adapter, make_test_settings(tmp_path))
    provider.devices[device.device_id] = device
    await provider.foreground_app(device)

    plan = await provider.preflight(CaptureRequest(device_id=device.device_id, app_id=app.app_id, groups=["cpu"]))

    assert plan.app == app
    assert plan.target.pid == 42
    adapter.get_app_metadata.assert_not_awaited()


@pytest.mark.asyncio
async def test_starting_collection_cancels_explicit_name_lookup_and_blocks_new_lookups(tmp_path):
    from helpers import create_test_app
    from canary.schemas import CaptureRequest

    application = create_test_app(make_test_settings(tmp_path))
    lifecycle = application.router.lifespan_context(application)
    await lifecycle.__aenter__()
    runtime = application.state.runtime
    manager = runtime.sessions
    device = next(d for d in (await manager.discover()).devices if d.platform == "android")
    provider = manager.registry.for_device(device.device_id)
    entered, cancelled = asyncio.Event(), asyncio.Event()

    async def slow_metadata(*args):
        if entered.is_set():
            pytest.fail("Metadata lookup must not start during collection")
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    provider.app_metadata = slow_metadata
    # The fake validates via metadata; real Android preflight validates with PM.
    provider._validate_app_identity = AsyncMock()
    provider.processes = AsyncMock(return_value=[provider._target])
    lookup = asyncio.create_task(manager.app_metadata(device.device_id, "com.example.canary", 0))
    await entered.wait()
    try:
        session = await manager.start_session(CaptureRequest(device_id=device.device_id, app_id="com.example.canary", groups=["cpu"], duration_sec=1))
        assert session["status"] in {"queued", "starting", "running"}
        assert cancelled.is_set()
        result = await asyncio.wait_for(lookup, timeout=1)
        assert result.state == "unavailable"
        assert (await manager.app_metadata(device.device_id, "com.example.canary", 0)).state == "unavailable"
    finally:
        lookup.cancel()
        await asyncio.gather(lookup, return_exceptions=True)
        await manager.shutdown()
        await lifecycle.__aexit__(None, None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize("processes,code", [
    ([{"pid": 42, "isApplication": True, "bundleIdentifier": "com.example.app"}], "foreground_state_unavailable"),
    ([{"foregroundRunning": False, "bundleIdentifier": "com.example.app"}], "no_foreground_app"),
    ([{"foregroundRunning": "false", "bundleIdentifier": "com.example.app"}], "foreground_state_unavailable"),
    ([{"foregroundRunning": True, "bundleIdentifier": "com.apple.springboard"}], "home_screen"),
    ([{"foregroundRunning": True, "bundleIdentifier": "com.example.a"}, {"foregroundRunning": True, "bundleIdentifier": "com.example.b"}], "multiple_foreground_apps"),
])
async def test_ios_never_guesses_from_running_processes(tmp_path, processes, code):
    from canary.adapters.base import ForegroundAppError
    adapter = Pymobiledevice3CliAdapter(make_test_settings(tmp_path))
    adapter._native_ids["iphone"] = "native"
    adapter._run_json = AsyncMock(return_value=processes)
    with pytest.raises(ForegroundAppError) as error:
        await adapter.get_foreground_app(DeviceInfo(device_id="iphone", name="iPhone", os_version="18"))
    assert error.value.reason_code == code


@pytest.mark.asyncio
async def test_old_ios_is_unsupported_without_querying_device(tmp_path):
    from canary.adapters.base import ForegroundAppError
    adapter = Pymobiledevice3CliAdapter(make_test_settings(tmp_path))
    with pytest.raises(ForegroundAppError) as error:
        await adapter.get_foreground_app(DeviceInfo(device_id="old", name="iPhone", os_version="16.7"))
    assert error.value.reason_code == "unsupported_version"


@pytest.mark.asyncio
async def test_ios_27_ignores_foreground_system_helpers_and_uses_localized_name(tmp_path):
    # Real iOS 27 response: keyboard, accessibility, SpringBoard and WebKit
    # may all be foreground alongside the application being used.
    adapter = Pymobiledevice3CliAdapter(make_test_settings(tmp_path))
    adapter._native_ids["iphone"] = "native"
    adapter._run_json = AsyncMock(return_value=[
        {"foregroundRunning": True, "isApplication": False, "name": "com.apple.WebKit.GPU", "pid": 11},
        {"foregroundRunning": True, "isApplication": True, "bundleIdentifier": "com.max.xiaoheihe", "displayLocalizedAppName": "小黑盒", "pid": 42},
        {"foregroundRunning": True, "isApplication": True, "bundleIdentifier": "com.apple.InputUI", "pid": 166},
        {"foregroundRunning": True, "isApplication": False, "bundleIdentifier": "com.apple.springboard", "pid": 37},
        {"foregroundRunning": True, "isApplication": True, "bundleIdentifier": "com.apple.AccessibilityUIServer", "pid": 179},
    ])
    app = await adapter.get_foreground_app(DeviceInfo(device_id="iphone", name="iPhone", os_version="27"))
    assert (app.app_id, app.name) == ("com.max.xiaoheihe", "小黑盒")


@pytest.mark.parametrize("failure,reason", [("tunnel", "ios_tunnel_required"), ("timeout", "detection_timeout")])
def test_detection_api_reports_preparation_and_timeout_without_clearing_apps(tmp_path, failure, reason):
    from canary.adapters.base import TunnelRequiredError
    client, _ = make_test_client(tmp_path)
    with client:
        runtime = client.app.state.runtime
        runtime.adapter.get_foreground_app = AsyncMock(side_effect=TunnelRequiredError("tunnel") if failure == "tunnel" else TimeoutError())
        response = client.get("/api/devices/TEST-IOS-0001/foreground-app")
        assert response.status_code == 200
        assert response.json()["reason_code"] == reason
        assert response.json()["app"] is None
        assert client.get("/api/devices/TEST-IOS-0001/apps").json()["apps"]
