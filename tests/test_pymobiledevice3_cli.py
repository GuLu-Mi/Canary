import asyncio
import tempfile
import unittest
from pathlib import Path

from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
from canary.settings import Settings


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
