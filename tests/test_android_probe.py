import asyncio
import importlib.util
from pathlib import Path
import pytest


def load():
    spec = importlib.util.spec_from_file_location("probe_android", Path(__file__).parents[1] / "scripts/probe_android.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_probe_rejects_shell_package():
    m = load()
    with pytest.raises(ValueError):
        asyncio.run(m.probe("test", "com.app;reboot", 0.01))


def test_probe_timeout_preserves_json_and_allowlist():
    from canary.adapters.adb import AdbTimeoutError

    m = load()

    class Adb:
        path = "adb"

        async def shell(self, *args, **kwargs):
            raise AdbTimeoutError("timeout")

        async def run(self, *args, **kwargs):
            raise AdbTimeoutError("timeout")

    result = asyncio.run(m.probe("test", "com.example.app", 0.01, adb=Adb()))
    assert set(result) == {
        "environment",
        "probes",
        "command_timings",
        "support_decisions",
    }
    assert result["probes"] and all(p["status"] in ("timeout", "no_target") for p in result["probes"])
    with pytest.raises(ValueError):
        m.allowed_command(["dumpsys", "gfxinfo", "com.example.app", "reset"])


def test_probe_distinguishes_missing_adb_and_unauthorized():
    from canary.adapters.adb import CompletedAdbCommand

    m = load()

    class Missing:
        async def shell(self, *args, **kwargs):
            raise FileNotFoundError("adb")

    class Unauthorized:
        async def shell(self, *args, **kwargs):
            return CompletedAdbCommand("", "error: device unauthorized", 1, 0.001)

    missing = asyncio.run(m.probe("fake", "com.example.app", 0.001, adb=Missing()))
    denied = asyncio.run(m.probe("fake", "com.example.app", 0.001, adb=Unauthorized()))
    assert missing["probes"][0]["status"] == "unsupported"
    assert denied["probes"][0]["status"] == "denied"


def test_saved_probe_omits_serial_and_unrelated_apps_and_network_totals():
    m = load()
    result = {
        "environment": {"serial": "private-serial", "ro.build.fingerprint": "private-fingerprint"},
        "probes": [
            {"name": "processes", "stdout": "12 10001 com.example.app\n13 10002 com.private.app", "stderr": "private"},
            {"name": "android.netstats.uid", "stdout": "private whole device counters", "stderr": ""},
        ],
    }
    sanitized = m.sanitize_result(result, "com.example.app")
    import json

    text = json.dumps(sanitized)
    assert "private" not in text
    assert "com.example.app" in text
    assert "device_id" in sanitized["environment"]


@pytest.mark.parametrize("api_level,source,expected", [(31, True, True), (36, False, False), (30, True, False)])
def test_probe_reports_screen_fps_support_without_app_frame_commands(api_level, source, expected):
    from canary.adapters.adb import CompletedAdbCommand

    m = load()

    class Adb:
        async def shell(self, serial, args, **kwargs):
            if args == ["getprop", "ro.build.version.sdk"]:
                text = str(api_level)
            elif args == ["perfetto", "--query"]:
                assert api_level >= 31
                text = "name: android.surfaceflinger.frametimeline" if source else "name: linux.ftrace"
            elif args[:2] in (["dumpsys", "window"], ["dumpsys", "SurfaceFlinger"], ["dumpsys", "gfxinfo"]):
                pytest.fail("Screen diagnostics must not inspect app frames")
            else:
                text = ""
            return CompletedAdbCommand(text, "", 0, 0)

    result = asyncio.run(m.probe("fake", "com.example.app", .01, adb=Adb()))
    assert result["support_decisions"]["android_screen_fps"]["valid_target_records"] is expected
    assert all(p["name"] not in {"layers", "window", "gfxinfo", "latency"} for p in result["probes"])
    m.allowed_command(["perfetto", "--query"])
    for command in [["dumpsys", "SurfaceFlinger", "--list"], ["dumpsys", "gfxinfo", "com.example.app", "framestats"]]:
        with pytest.raises(ValueError):
            m.allowed_command(command)


def test_probe_duration_limits_command_timeout_without_recording_frames():
    from canary.adapters.adb import AdbTimeoutError

    m = load()

    class Adb:
        async def shell(self, serial, args, **kwargs):
            assert 0 < kwargs["timeout_sec"] <= 0.01
            raise AdbTimeoutError("time budget exhausted")

    result = asyncio.run(m.probe("fake", "com.example.app", .01, adb=Adb()))
    assert result["probes"][0]["status"] == "timeout"
