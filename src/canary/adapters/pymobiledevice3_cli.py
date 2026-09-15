from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..schemas import AppInfo, DeviceInfo
from ..metric_catalog import device_id_for
from ..settings import Settings
from ..utils import format_tunneld_command, utc_now
from .base import (
    AdapterError,
    BaseMobileAdapter,
    DeveloperServicesError,
    ForegroundAppError,
    JsonlStreamHandle,
    StreamHandle,
    SubprocessJsonlFileStream,
    SubprocessLineStream,
    TunnelRequiredError,
)


@dataclass(slots=True)
class CommandResult:
    stdout: str
    stderr: str
    returncode: int


class Pymobiledevice3CliAdapter(BaseMobileAdapter):
    mode = "pymobiledevice3"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.python_bin = settings.pymobiledevice3_python
        self._tunneld_handle: StreamHandle | None = None
        self._native_ids: dict[str, str] = {}

    def _base_command(self) -> list[str]:
        return [self.python_bin, "-m", "pymobiledevice3", "--no-color"]

    def _classify_failure(self, stdout: str, stderr: str) -> Exception | None:
        text = "\n".join(part for part in (stdout, stderr) if part).strip()
        if not text:
            return None
        if "Unable to connect to Tunneld" in text:
            return TunnelRequiredError(
                "iOS 17+ developer services require tunneld. "
                "Please start it in a terminal first:\n"
                f"{format_tunneld_command(self.python_bin)}"
            )
        if "Failed to access an invalid lockdown service" in text or "DeveloperDiskImage.dmg" in text:
            return DeveloperServicesError(
                "Developer services are unavailable. Make sure Developer Mode is enabled and the device is ready for DVT access."
            )
        return None

    @staticmethod
    def ios_major(device: DeviceInfo) -> int:
        try:
            return int((device.os_version or "0").split(".")[0])
        except ValueError:
            return 0

    def _native_id(self, device: DeviceInfo) -> str:
        try:
            return self._native_ids[device.device_id]
        except KeyError as exc:
            raise AdapterError("设备尚未发现，请刷新设备列表") from exc

    def _device_args(self, device: DeviceInfo, *, developer: bool = False) -> list[str]:
        mode = self.settings.device_selector_mode
        if mode == "udid":
            return ["--udid", self._native_id(device)]
        if mode == "tunnel":
            return ["--tunnel", self._native_id(device)]
        if developer and self.settings.prefer_tunnel_for_ios17:
            ios_major = self.ios_major(device)
            if ios_major is not None and ios_major >= 17:
                return ["--tunnel", self._native_id(device)]
        return ["--udid", self._native_id(device)]

    def _helper_env(self) -> dict[str, str]:
        env = os.environ.copy()
        src_dir = str((self.settings.base_dir / "src").resolve())
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = src_dir if not existing else f"{src_dir}{os.pathsep}{existing}"
        return env

    def _helper_selector(self, device: DeviceInfo) -> str:
        mode = self.settings.device_selector_mode
        if mode in {"udid", "tunnel"}:
            return mode
        if self.settings.prefer_tunnel_for_ios17 and (self.ios_major(device) or 0) >= 17:
            return "tunnel"
        return "udid"

    def _metric_helper_command(self, stream_name: str, device: DeviceInfo, pid: int, output_path: Path) -> list[str]:
        return [
            self.python_bin,
            "-m",
            "canary.metric_stream_helper",
            stream_name,
            "--selector",
            self._helper_selector(device),
            "--device",
            self._native_id(device),
            "--pid",
            str(pid),
            "--output",
            str(output_path),
        ]

    async def _run(
        self,
        command: list[str],
        *,
        timeout: float = 30.0,
        check: bool = True,
    ) -> CommandResult:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except BaseException:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
            try:
                await asyncio.wait_for(process.communicate(), timeout=1)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.communicate()
            raise
        result = CommandResult(
            stdout=stdout_bytes.decode("utf-8", errors="replace"),
            stderr=stderr_bytes.decode("utf-8", errors="replace"),
            returncode=int(process.returncode or 0),
        )
        classified = self._classify_failure(result.stdout, result.stderr)
        if classified is not None:
            raise classified
        if check and result.returncode != 0:
            raise AdapterError(
                f"Command failed ({result.returncode}): {' '.join(command)}\n{result.stderr or result.stdout}"
            )
        return result

    async def _run_json(self, command: list[str], *, timeout: float = 30.0) -> Any:
        result = await self._run(command, timeout=timeout)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise AdapterError(f"Failed to parse JSON from {' '.join(command)}\n{result.stdout}") from exc

    async def list_devices(self) -> list[DeviceInfo]:
        data = await self._run_json(self._base_command() + ["usbmux", "list"], timeout=20.0)
        if not isinstance(data, list):
            raise AdapterError("Unexpected usbmux list payload")
        devices = []
        for item in data:
            if not isinstance(item, dict):
                continue
            connection_type = (item.get("ConnectionType") or "").strip()
            if connection_type and connection_type.upper() != "USB":
                continue
            native_id = item.get("UniqueDeviceID") or item.get("Identifier")
            if not native_id:
                continue
            public_id = device_id_for("ios", native_id)
            self._native_ids[public_id] = native_id
            devices.append(
                DeviceInfo(
                    device_id=public_id,
                    name=item.get("DeviceName") or item.get("Identifier") or "Unknown iOS Device",
                    model=item.get("ProductType"),
                    os_version=item.get("ProductVersion"),
                    build_version=item.get("BuildVersion"),
                    connection_type=connection_type or None,
                    device_class=item.get("DeviceClass"),
                    last_seen_at=utc_now(),
                    raw=item,
                )
            )
        return devices

    async def get_device_hardware_info(self, device: DeviceInfo) -> dict[str, Any]:
        """通过 developer dvt device-information 获取设备硬件信息。"""
        command = self._base_command() + [
            "developer",
            "dvt",
            "device-information",
            *self._device_args(device, developer=True),
        ]
        try:
            data = await self._run_json(command, timeout=10.0)
        except AdapterError:
            return {}
        return data if isinstance(data, dict) else {}

    async def list_apps(self, device: DeviceInfo) -> list[AppInfo]:
        data = await self._run_json(
            self._base_command() + ["apps", "list", *self._device_args(device), "--type", "User"],
            timeout=60.0,
        )
        apps: list[AppInfo] = []
        if isinstance(data, dict):
            iterable = data.items()
        elif isinstance(data, list):
            iterable = []
            for item in data:
                if isinstance(item, dict):
                    app_id = item.get("CFBundleIdentifier") or item.get("bundleIdentifier") or item.get("BundleIdentifier")
                    if app_id:
                        iterable.append((app_id, item))
        else:
            iterable = []

        for app_id, metadata in iterable:
            if not isinstance(metadata, dict):
                continue
            apps.append(
                AppInfo(
                    app_id=app_id,
                    name=metadata.get("CFBundleDisplayName")
                    or metadata.get("CFBundleName")
                    or metadata.get("DisplayName")
                    or app_id,
                    app_type=metadata.get("ApplicationType"),
                    version=metadata.get("CFBundleVersion"),
                    short_version=metadata.get("CFBundleShortVersionString"),
                    executable_name=metadata.get("CFBundleExecutable"),
                    raw=metadata,
                )
            )
        apps.sort(key=lambda item: item.name.lower())
        return apps

    async def get_foreground_app(self, device: DeviceInfo) -> AppInfo:
        if self.ios_major(device) < 17:
            raise ForegroundAppError("unsupported", "unsupported_version", "当前应用检测需要 iOS 17 或更高版本，请手动选择应用")
        processes = await self._run_json(
            self._base_command() + ["developer", "dvt", "proclist", *self._device_args(device, developer=True)],
            timeout=8,
        )
        if not isinstance(processes, list) or not any(
            isinstance(p, dict) and isinstance(p.get("foregroundRunning"), bool) for p in processes
        ):
            raise ForegroundAppError("unsupported", "foreground_state_unavailable", "当前系统未提供前台应用状态，请手动选择应用")
        foreground = [p for p in processes if isinstance(p, dict) and p.get("foregroundRunning") is True]
        system_ui = {"com.apple.springboard", "com.apple.InputUI", "com.apple.AccessibilityUIServer"}
        applications = [p for p in foreground if p.get("isApplication") is not False and p.get("bundleIdentifier") not in system_ui]
        if not applications and any(p.get("bundleIdentifier") == "com.apple.springboard" for p in foreground):
            raise ForegroundAppError("not_found", "home_screen", "当前显示的是桌面或锁屏，请打开目标应用后重试")
        foreground = applications
        identifiers = {p["bundleIdentifier"] for p in foreground if isinstance(p.get("bundleIdentifier"), str) and p["bundleIdentifier"].strip()}
        if foreground and (not identifiers or any(not p.get("bundleIdentifier") for p in foreground)):
            raise ForegroundAppError("unsupported", "foreground_state_unavailable", "无法确定前台应用标识，请手动选择应用")
        if not identifiers:
            raise ForegroundAppError("not_found", "no_foreground_app", "未检测到前台应用，请解锁手机并打开目标应用后重试")
        if len(identifiers) > 1:
            raise ForegroundAppError("ambiguous", "multiple_foreground_apps", "检测到多个前台应用，请聚焦目标应用后重试")
        app_id = next(iter(identifiers))
        name = next((p.get("displayLocalizedAppName") for p in foreground if isinstance(p.get("displayLocalizedAppName"), str) and p["displayLocalizedAppName"].strip()), None)
        if name:
            return AppInfo(app_id=app_id, name=name, name_source="system")
        return AppInfo(app_id=app_id, name=app_id, name_source="package_fallback")

    async def get_app_metadata(self, device: DeviceInfo, app_id: str) -> AppInfo:
        # Query just this bundle, including system apps omitted from the picker list.
        app = AppInfo(app_id=app_id, name=app_id, name_source="package_fallback")
        try:
            data = await self._run_json(
                self._base_command() + ["apps", "query", *self._device_args(device), app_id], timeout=8,
            )
            metadata = data.get(app_id) if isinstance(data, dict) else None
            if isinstance(metadata, dict):
                name = metadata.get("CFBundleDisplayName") or metadata.get("CFBundleName")
                app = app.model_copy(update={
                    "name": name or app_id, "name_source": "system" if name else "package_fallback",
                    "app_type": metadata.get("ApplicationType"), "version": metadata.get("CFBundleVersion"),
                    "short_version": metadata.get("CFBundleShortVersionString"),
                })
        except (AdapterError, TimeoutError):
            pass  # App identity is enough for selection; a label is optional.
        return app

    async def get_process_pid(self, device: DeviceInfo, app_id: str) -> int | None:
        command = self._base_command() + [
            "developer",
            "dvt",
            "process-id-for-bundle-id",
            *self._device_args(device, developer=True),
            app_id,
        ]
        try:
            result = await self._run(command, timeout=30.0, check=False)
        except (TunnelRequiredError, DeveloperServicesError):
            raise
        except AdapterError:
            return None
        text = result.stdout.strip()
        if result.returncode != 0 or not text:
            classified = self._classify_failure(result.stdout, result.stderr)
            if classified is not None:
                raise classified
            return None
        try:
            pid = int(text.splitlines()[-1].strip())
        except ValueError:
            return None
        # PID 0 不是有效的用户应用进程，过滤掉
        return pid if pid > 0 else None

    async def _spawn_lines(self, command: list[str]) -> SubprocessLineStream:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        return SubprocessLineStream(process)

    async def _spawn_metric_helper(self, command: list[str], output_path: Path) -> JsonlStreamHandle:
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=self._helper_env(),
        )
        return SubprocessJsonlFileStream(process, output_path)

    async def start_sysmon_stream(self, device: DeviceInfo, pid: int, interval_ms: int) -> JsonlStreamHandle:
        fd, filename = tempfile.mkstemp(prefix="ios-perf-sysmon-", suffix=".jsonl")
        os.close(fd)
        temp_file = Path(filename)
        try:
            command = self._metric_helper_command("sysmon", device, pid, temp_file) + ["--interval", str(interval_ms)]
            return await self._spawn_metric_helper(command, temp_file)
        except BaseException:
            temp_file.unlink(missing_ok=True)
            raise

    async def start_energy_stream(self, device: DeviceInfo, pid: int) -> SubprocessLineStream:
        command = self._base_command() + [
            "developer",
            "dvt",
            "energy",
            *self._device_args(device, developer=True),
            str(pid),
        ]
        return await self._spawn_lines(command)

    async def start_network_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        fd, filename = tempfile.mkstemp(prefix="ios-perf-network-", suffix=".jsonl")
        os.close(fd)
        temp_file = Path(filename)
        try:
            return await self._spawn_metric_helper(self._metric_helper_command("network", device, pid, temp_file), temp_file)
        except BaseException:
            temp_file.unlink(missing_ok=True)
            raise

    async def start_graphics_stream(self, device: DeviceInfo, pid: int) -> JsonlStreamHandle:
        fd, filename = tempfile.mkstemp(prefix="ios-perf-graphics-", suffix=".jsonl")
        os.close(fd)
        temp_file = Path(filename)
        try:
            return await self._spawn_metric_helper(self._metric_helper_command("graphics", device, pid, temp_file), temp_file)
        except BaseException:
            temp_file.unlink(missing_ok=True)
            raise

    async def start_tunneld(self) -> StreamHandle | None:
        if self._tunneld_handle is not None:
            return self._tunneld_handle
        base = [*self._base_command(), "remote", "tunneld"]
        if sys.platform != "win32":
            base.insert(1, "-B")  # Keep sudo from writing root-owned __pycache__ into the virtual environment.
        # Windows 上没有 sudo，管理员权限由用户自行保证
        command = base if sys.platform == "win32" else ["sudo", "-n", *base]
        manual_hint = format_tunneld_command(self.python_bin)
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        await asyncio.sleep(0.5)
        if process.returncode is not None and process.returncode != 0:
            output = b""
            if process.stdout is not None:
                output = await process.stdout.read()
            text = output.decode("utf-8", errors="replace").strip()
            raise TunnelRequiredError(
                "无法从网络服务自动启动隧道。"
                "请在终端中运行此命令：\n"
                f"{manual_hint}\n"
                f"{text}"
            )
        self._tunneld_handle = SubprocessLineStream(process)
        return self._tunneld_handle

    async def tunneld_running(self) -> bool:
        if self._tunneld_handle is not None:
            return True
        # 跨平台：尝试连接 tunneld 默认 HTTP 端口 (pymobiledevice3 默认 49151)
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", 49151), timeout=2.0,
            )
            writer.close()
            await writer.wait_closed()
            return True
        except (OSError, asyncio.TimeoutError):
            pass
        # Unix fallback: pgrep（Windows 上不存在，会跳过）
        pgrep = shutil.which("pgrep")
        if pgrep:
            result = await self._run(
                [pgrep, "-f", "pymobiledevice3 remote tunneld"],
                timeout=5.0, check=False,
            )
            return result.returncode == 0
        return False
