"""Deterministic iOS stream fixtures used only by tests and the E2E server."""

from __future__ import annotations

import asyncio
import json
import time
from typing import AsyncIterator

from canary.adapters.base import BaseMobileAdapter, JsonlStreamHandle, LineStreamHandle
from canary.schemas import AppInfo, DeviceInfo
from canary.utils import utc_now


class FakeJsonlStream(JsonlStreamHandle):
    def __init__(self, payload: dict, interval: float = 1):
        self.payload = payload
        self.interval = interval
        self.stopped = asyncio.Event()

    async def iter_objects(self) -> AsyncIterator[dict]:
        sequence = 0
        while not self.stopped.is_set():
            sequence += 1
            payload = {**self.payload, "timestamp": utc_now().isoformat()}
            if "cpuUsage" in payload:
                elapsed_ns = round(sequence * self.interval * 1e9)
                payload.update(
                    uniqueID=1, cpuTotalUser=round(payload["cpuUsage"] * elapsed_ns / 100),
                    cpuTotalSystem=0, procAge=10_000_000_000 + elapsed_ns,
                    snapshot_sequence=sequence, received_monotonic_ns=time.monotonic_ns(),
                )
            yield payload
            try:
                await asyncio.wait_for(self.stopped.wait(), self.interval)
            except TimeoutError:
                pass

    async def stop(self):
        self.stopped.set()


class FakeEnergyStream(LineStreamHandle):
    def __init__(self):
        self.stream = FakeJsonlStream({"energy_impact": 4.5, "cpu_energy": 1.2, "gpu_energy": 0.7})

    async def iter_lines(self) -> AsyncIterator[str]:
        async for payload in self.stream.iter_objects():
            yield json.dumps(payload)

    async def stop(self):
        await self.stream.stop()


class FakeIOSAdapter(BaseMobileAdapter):
    mode = "test-fixture"

    async def list_devices(self):
        return [DeviceInfo(
            device_id="TEST-IOS-0001",
            name="Test iPhone 16 Pro",
            model="iPhone17,2",
            os_version="18.3",
            build_version="22D68",
            connection_type="test",
            device_class="iPhone",
            cpu_core_count=6,
            last_seen_at=utc_now(),
            raw={"test_fixture": True},
        )]

    async def list_apps(self, device):
        return [
            AppInfo(app_id="com.demo.shopping", name="Test Shop", short_version="5.2.1", version="50201"),
            AppInfo(app_id="com.demo.video", name="Test Video", short_version="8.1.0", version="80100"),
            AppInfo(app_id="com.demo.superapp", name="Test Super App", short_version="3.9.4", version="30904"),
        ]

    async def get_process_pid(self, device, app_id):
        return 4242

    async def get_foreground_app(self, device):
        return (await self.list_apps(device))[0]

    async def start_sysmon_stream(self, device, pid, interval_ms):
        return FakeJsonlStream({
            "pid": pid, "name": "TestApp", "cpuUsage": 36,
            "physFootprint": 300 * 1024 * 1024,
            "memResidentSize": 200 * 1024 * 1024, "threadCount": 24,
        }, interval_ms / 1000)

    async def start_energy_stream(self, device, pid):
        return FakeEnergyStream()

    async def start_network_stream(self, device, pid):
        return FakeJsonlStream({"pid": pid, "app_network_kbps": 128, "activeConnections": 2})

    async def start_graphics_stream(self, device, pid):
        return FakeJsonlStream({"pid": pid, "app_fps": 60, "source_key": "test.fps"})

    async def tunneld_running(self):
        # Exercise ordinary iOS 17+ preflight/UI rules without starting a tunnel.
        return True
