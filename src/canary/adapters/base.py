from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections import deque
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, AsyncIterator

from ..schemas import AppInfo, DeviceInfo, ForegroundAppStatus

logger = logging.getLogger(__name__)


class AdapterError(RuntimeError):
    pass


class TunnelRequiredError(AdapterError):
    pass


class DeveloperServicesError(AdapterError):
    pass


class ForegroundAppError(AdapterError):
    def __init__(self, status: ForegroundAppStatus, reason_code: str, message: str):
        super().__init__(message)
        self.status = status
        self.reason_code = reason_code


class StreamHandle(ABC):
    @abstractmethod
    async def stop(self) -> None:
        raise NotImplementedError


class LineStreamHandle(StreamHandle, ABC):
    @abstractmethod
    async def iter_lines(self) -> AsyncIterator[str]:
        raise NotImplementedError


class JsonlStreamHandle(StreamHandle, ABC):
    @abstractmethod
    async def iter_objects(self) -> AsyncIterator[dict[str, Any]]:
        raise NotImplementedError


class BaseMobileAdapter(ABC):
    mode: str = "real"

    async def get_foreground_app(self, device: DeviceInfo) -> AppInfo:
        raise ForegroundAppError("unsupported", "foreground_state_unavailable", "当前设备暂不支持检测，请手动选择应用")

    async def get_app_metadata(self, device: DeviceInfo, app_id: str) -> AppInfo:
        return next((app for app in await self.list_apps(device) if app.app_id == app_id),
                    AppInfo(app_id=app_id, name=app_id, name_source="package_fallback"))

    @abstractmethod
    async def list_devices(self) -> list[DeviceInfo]:
        raise NotImplementedError

    @abstractmethod
    async def list_apps(self, device: DeviceInfo) -> list[AppInfo]:
        raise NotImplementedError

    @abstractmethod
    async def get_process_pid(self, device: DeviceInfo, app_id: str) -> int | None:
        raise NotImplementedError

    @abstractmethod
    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        raise NotImplementedError

    @abstractmethod
    async def start_energy_stream(self, device: DeviceInfo, pid: int) -> LineStreamHandle:
        raise NotImplementedError

    @abstractmethod
    async def start_network_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        raise NotImplementedError

    @abstractmethod
    async def start_graphics_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        raise NotImplementedError

    async def start_tunneld(self) -> StreamHandle | None:
        return None

    async def tunneld_running(self) -> bool:
        return False

    async def get_device_hardware_info(self, device: DeviceInfo) -> dict[str, Any]:
        """获取设备硬件信息（含 CPU 核心数等）。子类可覆盖实现。"""
        return {}


class SubprocessLineStream(LineStreamHandle):
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process
        self._recent_lines: deque[str] = deque(maxlen=20)

    async def iter_lines(self) -> AsyncIterator[str]:
        assert self.process.stdout is not None
        while True:
            line = await self.process.stdout.readline()
            if not line:
                break
            text = line.decode("utf-8", errors="replace").rstrip("\n")
            self._recent_lines.append(text)
            yield text

    def describe_exit(self) -> dict[str, Any]:
        return {
            "returncode": self.process.returncode,
            "recent_output": "\n".join(self._recent_lines),
        }

    async def stop(self) -> None:
        if self.process.returncode is not None:
            return
        self.process.terminate()
        try:
            await asyncio.wait_for(self.process.wait(), timeout=1)
        except asyncio.TimeoutError:
            self.process.kill()
            await self.process.wait()


class SubprocessJsonlFileStream(JsonlStreamHandle):
    def __init__(self, process: asyncio.subprocess.Process, output_path: Path) -> None:
        self.process = process
        self.output_path = output_path
        self._offset = 0
        self._recent_lines: deque[str] = deque(maxlen=20)
        self._stdout_task = asyncio.create_task(self._capture_stdout())

    async def _capture_stdout(self) -> None:
        if self.process.stdout is None:
            return
        while True:
            line = await self.process.stdout.readline()
            if not line:
                break
            self._recent_lines.append(line.decode("utf-8", errors="replace").rstrip("\n"))

    async def iter_objects(self) -> AsyncIterator[dict[str, Any]]:
        while True:
            if self.output_path.exists():
                with self.output_path.open("r", encoding="utf-8") as handle:
                    handle.seek(self._offset)
                    while True:
                        line = handle.readline()
                        if not line:
                            break
                        self._offset = handle.tell()
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            logger.warning("Skipping malformed JSONL line: %s", line.rstrip())
                            continue
                        if isinstance(data, dict):
                            yield data
            if self.process.returncode is not None:
                if self.output_path.exists():
                    with self.output_path.open("r", encoding="utf-8") as handle:
                        handle.seek(self._offset)
                        while True:
                            line = handle.readline()
                            if not line:
                                break
                            self._offset = handle.tell()
                            try:
                                data = json.loads(line)
                            except json.JSONDecodeError:
                                logger.warning("Skipping malformed JSONL line: %s", line.rstrip())
                                continue
                            if isinstance(data, dict):
                                yield data
                break
            await asyncio.sleep(0.25)

    def describe_exit(self) -> dict[str, Any]:
        return {
            "returncode": self.process.returncode,
            "recent_output": "\n".join(self._recent_lines),
        }

    async def _shutdown_stdout_capture(self) -> None:
        if self._stdout_task.done():
            with contextlib.suppress(Exception):
                await self._stdout_task
            return
        self._stdout_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._stdout_task

    async def stop(self) -> None:
        if self.process.returncode is not None:
            await self._shutdown_stdout_capture()
            self._cleanup_output_file()
            return
        self.process.terminate()
        try:
            await asyncio.wait_for(self.process.wait(), timeout=1)
        except asyncio.TimeoutError:
            self.process.kill()
            await self.process.wait()
        await self._shutdown_stdout_capture()
        self._cleanup_output_file()

    def _cleanup_output_file(self) -> None:
        """删除采集流产生的临时 JSONL 文件。"""
        with contextlib.suppress(OSError):
            if self.output_path.exists():
                self.output_path.unlink()
