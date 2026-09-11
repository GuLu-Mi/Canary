import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from canary.adapters.base import TunnelRequiredError
from canary.adapters.ios import IOSProvider
from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
from canary.settings import Settings


@pytest.mark.asyncio
@pytest.mark.parametrize("platform,python_path,expected", [
    ("darwin", "/Applications/Canary Project/.venv/bin/python", "sudo '/Applications/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld"),
    ("linux", "/opt/Canary Project/.venv/bin/python", "sudo '/opt/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld"),
    ("win32", r"C:\Canary Project\.venv\Scripts\python.exe", '"C:\\Canary Project\\.venv\\Scripts\\python.exe" -m pymobiledevice3 remote tunneld'),
])
async def test_tunnel_recovery_errors_use_the_configured_interpreter(tmp_path, monkeypatch, platform, python_path, expected):
    settings = Settings.from_env(tmp_path)
    settings.pymobiledevice3_python = python_path
    adapter = Pymobiledevice3CliAdapter(settings)
    process = SimpleNamespace(
        returncode=1,
        communicate=AsyncMock(return_value=(b"", b"Unable to connect to Tunneld")),
        stdout=SimpleNamespace(read=AsyncMock(return_value=b"Permission denied")),
    )
    monkeypatch.setattr("sys.platform", platform)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=process))
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    with pytest.raises(TunnelRequiredError) as device_error:
        await adapter._run([python_path, "-m", "pymobiledevice3", "lockdown", "info"])
    assert str(device_error.value).splitlines()[-1] == expected

    with pytest.raises(TunnelRequiredError) as startup_error:
        await adapter.start_tunneld()
    assert str(startup_error.value).splitlines()[-2] == expected
    assert IOSProvider(adapter, settings).tunnel_command() == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["darwin", "linux", "win32"])
async def test_tunnel_start_disables_bytecode_before_running_python_as_root(tmp_path, monkeypatch, platform):
    settings = Settings.from_env(tmp_path)
    settings.pymobiledevice3_python = "/test/Canary Project/.venv/bin/python"
    adapter = Pymobiledevice3CliAdapter(settings)
    spawn = AsyncMock(return_value=SimpleNamespace(returncode=None))
    monkeypatch.setattr("canary.adapters.pymobiledevice3_cli.sys.platform", platform)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    await adapter.start_tunneld()

    prefix = [] if platform == "win32" else ["sudo", "-n"]
    flags = [] if platform == "win32" else ["-B"]
    assert spawn.call_args.args == (
        *prefix, settings.pymobiledevice3_python, *flags,
        "-m", "pymobiledevice3", "--no-color", "remote", "tunneld",
    )


class StubPymobiledevice3CliAdapter(Pymobiledevice3CliAdapter):
    def __init__(self, settings: Settings, payload: list[dict[str, str]]) -> None:
        super().__init__(settings)
        self.payload = payload

    async def _run_json(self, command: list[str], *, timeout: float = 30.0):
        return self.payload


class Pymobiledevice3CliAdapterTests(unittest.TestCase):
    def test_list_devices_keeps_only_usb_connections(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings = Settings.from_env(Path(temp_dir))
            adapter = StubPymobiledevice3CliAdapter(
                settings,
                [
                    {
                        "UniqueDeviceID": "USB-DEVICE",
                        "DeviceName": "Wired Phone",
                        "ProductType": "iPhone17,2",
                        "ProductVersion": "26.4",
                        "BuildVersion": "23E246",
                        "ConnectionType": "USB",
                        "DeviceClass": "iPhone",
                    },
                    {
                        "UniqueDeviceID": "USB-DEVICE",
                        "DeviceName": "Wired Phone",
                        "ProductType": "iPhone17,2",
                        "ProductVersion": "26.4",
                        "BuildVersion": "23E246",
                        "ConnectionType": "Network",
                        "DeviceClass": "iPhone",
                    },
                    {
                        "UniqueDeviceID": "NETWORK-ONLY",
                        "DeviceName": "Wireless Phone",
                        "ProductType": "iPhone17,2",
                        "ProductVersion": "26.4",
                        "BuildVersion": "23E246",
                        "ConnectionType": "Network",
                        "DeviceClass": "iPhone",
                    },
                ],
            )

            devices = asyncio.run(adapter.list_devices())

            self.assertEqual(len(devices), 1)
            self.assertEqual(adapter._device_args(devices[0]), ["--udid", "USB-DEVICE"])
            self.assertEqual(devices[0].connection_type, "USB")
