from __future__ import annotations

import asyncio
import contextlib
import json
import math
import random
import tempfile
from pathlib import Path
from typing import Any, AsyncIterator

from ..schemas import AppInfo, DeviceInfo
from ..utils import utc_now
from .base import BaseMobileAdapter, JsonlStreamHandle, LineStreamHandle, StreamHandle


class MockJsonlStream(JsonlStreamHandle):
    def __init__(self, writer_task: asyncio.Task[None], file_path: Path) -> None:
        self.writer_task = writer_task
        self.file_path = file_path
        self._offset = 0

    async def iter_objects(self) -> AsyncIterator[dict[str, Any]]:
        while True:
            if self.file_path.exists():
                with self.file_path.open("r", encoding="utf-8") as handle:
                    handle.seek(self._offset)
                    while True:
                        line = handle.readline()
                        if not line:
                            break
                        self._offset = handle.tell()
                        yield json.loads(line)
            if self.writer_task.done():
                break
            await asyncio.sleep(0.25)

    async def stop(self) -> None:
        self.writer_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.writer_task
        self._cleanup_output_file()

    def _cleanup_output_file(self) -> None:
        """删除采集流产生的临时 JSONL 文件。"""
        with contextlib.suppress(OSError):
            if self.file_path.exists():
                self.file_path.unlink()


class MockLineStream(LineStreamHandle):
    def __init__(self, producer_task: asyncio.Task[None], queue: asyncio.Queue[str]) -> None:
        self.producer_task = producer_task
        self.queue = queue

    async def iter_lines(self) -> AsyncIterator[str]:
        while True:
            if self.producer_task.done() and self.queue.empty():
                break
            line = await self.queue.get()
            if line == "__EOF__":
                break
            yield line

    async def stop(self) -> None:
        self.producer_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.producer_task


class MockCaptureHandle(StreamHandle):
    def __init__(self, writer_task: asyncio.Task[None]) -> None:
        self.writer_task = writer_task

    async def stop(self) -> None:
        self.writer_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.writer_task



class MockAdapter(BaseMobileAdapter):
    mode = "mock"

    def __init__(self) -> None:
        self._rng = random.Random(7)

    async def list_devices(self) -> list[DeviceInfo]:
        return [
            DeviceInfo(
                udid="MOCK-00008140",
                name="Mock iPhone 16 Pro",
                product_type="iPhone17,2",
                product_version="18.3",
                build_version="22D68",
                connection_type="USB",
                device_class="iPhone",
                cpu_core_count=6,
                last_seen_at=utc_now(),
                raw={"mock": True},
            )
        ]

    async def list_apps(self, device: DeviceInfo) -> list[AppInfo]:
        return [
            AppInfo(bundle_id="com.demo.shopping", name="Demo Shop", short_version="5.2.1", version="50201"),
            AppInfo(bundle_id="com.demo.video", name="Demo Video", short_version="8.1.0", version="80100"),
            AppInfo(bundle_id="com.demo.superapp", name="Demo Super App", short_version="3.9.4", version="30904"),
        ]

    async def get_process_pid(self, device: DeviceInfo, bundle_id: str) -> int | None:
        return 4000 + abs(hash(bundle_id)) % 1000

    async def get_battery_snapshot(self, device: DeviceInfo) -> dict[str, Any]:
        now = utc_now().timestamp()
        return {
            "InstantAmperage": -180 + int(math.sin(now / 10.0) * 35),
            "Temperature": 3520 + int(abs(math.sin(now / 18.0)) * 180),
            "Voltage": 4350 + int(abs(math.cos(now / 11.0)) * 60),
            "IsCharging": False,
            "CurrentCapacity": 92 - int((now // 60) % 10),
        }

    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        path = Path(tempfile.mkstemp(prefix="mock-sysmon-", suffix=".jsonl")[1])

        async def writer() -> None:
            tick = 0
            while True:
                tick += 1
                payload = {
                    "pid": pid,
                    "name": "MockApp",
                    "cpuUsage": round(18 + abs(math.sin(tick / 3.0)) * 42 + self._rng.random() * 3, 3),
                    "physFootprint": int((280 + abs(math.sin(tick / 5.0)) * 210) * 1024 * 1024),
                    "memResidentSize": int((190 + abs(math.cos(tick / 4.0)) * 110) * 1024 * 1024),
                    "threadCount": 22 + tick % 6,
                    "timestamp": utc_now().isoformat(),
                }
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload) + "\n")
                await asyncio.sleep(interval_ms / 1000)

        return MockJsonlStream(asyncio.create_task(writer()), path)

    async def start_energy_stream(self, device: DeviceInfo, pid: int) -> LineStreamHandle:
        queue: asyncio.Queue[str] = asyncio.Queue()

        async def producer() -> None:
            tick = 0
            while True:
                tick += 1
                payload = {
                    "energy_impact": round(4.5 + abs(math.sin(tick / 3.0)) * 6.2, 3),
                    "cpu_energy": round(1.2 + abs(math.sin(tick / 2.0)) * 3.6, 3),
                    "gpu_energy": round(0.7 + abs(math.cos(tick / 2.8)) * 2.1, 3),
                }
                await queue.put(json.dumps(payload))
                await asyncio.sleep(1.2)

        return MockLineStream(asyncio.create_task(producer()), queue)

    async def start_network_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        path = Path(tempfile.mkstemp(prefix="mock-network-", suffix=".jsonl")[1])

        async def writer() -> None:
            tick = 0
            while True:
                tick += 1
                payload = {
                    "pid": pid,
                    "app_network_kbps": round(32 + abs(math.sin(tick / 2.5)) * 420 + self._rng.random() * 18, 3),
                    "activeConnections": 1 + tick % 4,
                    "timestamp": utc_now().isoformat(),
                }
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload) + "\n")
                await asyncio.sleep(1.0)

        return MockJsonlStream(asyncio.create_task(writer()), path)

    async def start_graphics_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        path = Path(tempfile.mkstemp(prefix="mock-graphics-", suffix=".jsonl")[1])

        async def writer() -> None:
            tick = 0
            while True:
                tick += 1
                payload = {
                    "pid": pid,
                    "app_fps": round(46 + abs(math.sin(tick / 3.2)) * 13 + self._rng.random() * 1.5, 3),
                    "source_key": "mock.fps",
                    "timestamp": utc_now().isoformat(),
                }
                with path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(payload) + "\n")
                await asyncio.sleep(1.0)

        return MockJsonlStream(asyncio.create_task(writer()), path)

    async def start_tunneld(self) -> StreamHandle | None:
        return None

    async def tunneld_running(self) -> bool:
        return True
