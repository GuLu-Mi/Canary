from __future__ import annotations

import shlex
import subprocess
import sys

from ..collectors.ios import IOSCollector
from ..metric_catalog import GROUP_ORDER, ios_definitions
from ..schemas import (
    AppInfo,
    AppListResponse,
    AppMetadataResponse,
    CapabilityResponse,
    CapturePlan,
    CaptureRequest,
    MetricCapability,
    ProcessTarget,
    ProviderStatus,
)
from ..utils import utc_now_iso


class IOSProvider:
    platform = "ios"

    def __init__(self, adapter, settings):
        self.adapter, self.settings = adapter, settings
        self.devices = {}
        self._apps = {}

    def tunnel_command(self):
        command = [self.settings.pymobiledevice3_python, "-m", "pymobiledevice3", "remote", "tunneld"]
        return subprocess.list2cmdline(command) if sys.platform == "win32" else shlex.join(["sudo", *command])

    async def status(self):
        tunnel = await self.adapter.tunneld_running()
        return ProviderStatus(platform="ios", state="ready", tunnel_running=tunnel, command=self.tunnel_command())

    async def discover(self):
        devices = await self.adapter.list_devices()
        self.devices = {d.device_id: d for d in devices}
        return devices

    async def list_apps(self, device):
        apps = await self.adapter.list_apps(device)
        self._apps[device.device_id] = {a.app_id: a for a in apps}
        return AppListResponse(apps=apps)

    async def app_metadata(self, device, app_id, user_id=None):
        if device.device_id not in self._apps:
            await self.list_apps(device)
        app = self._apps[device.device_id].get(app_id)
        return AppMetadataResponse(
            app=app or AppInfo(app_id=app_id, name=app_id, name_source="package_fallback"), state="ready" if app else "unavailable"
        )

    async def capabilities(self, device, app_id, user_id=None, process_pid=None):
        definitions = ios_definitions(list(GROUP_ORDER))
        try:
            major = int((device.os_version or "0").split(".")[0])
        except ValueError:
            major = 0
        reason = None
        processes = []
        if device.state != "ready":
            reason = "请连接并信任这台 iPhone"
        elif major >= 17 and not await self.adapter.tunneld_running():
            reason = "请先启动 iOS 开发服务隧道"
        else:
            pid = await self.adapter.get_process_pid(device, app_id)
            if pid:
                processes = [ProcessTarget(pid=pid, process_name=app_id)]
            else:
                reason = "请打开目标应用，并保持应用运行"
        capabilities = [
            MetricCapability(
                group=group,
                state="needs_action" if reason else "available",
                definitions=[d for d in definitions if d.group == group],
                reason_code="ios_preparation" if reason else None,
                message=reason,
                action=self.tunnel_command() if reason and "隧道" in reason else None,
            )
            for group in GROUP_ORDER
        ]
        return CapabilityResponse(
            device_id=device.device_id, app_id=app_id, capabilities=capabilities, processes=processes, checked_at=utc_now_iso()
        )

    async def preflight(self, request: CaptureRequest):
        device = self.devices.get(request.device_id)
        if device is None:
            raise LookupError("设备未找到，请刷新设备列表")
        if request.user_id is not None or request.experimental_metrics:
            raise ValueError("iOS 不支持这些 Android 采集选项")
        caps = await self.capabilities(device, request.app_id)
        selected = [c for c in caps.capabilities if c.group in request.groups]
        if any(c.state != "available" for c in selected):
            problem = next(c for c in selected if c.state != "available")
            raise ValueError("\n".join(x for x in [problem.message, problem.action] if x))
        target = caps.processes[0]
        if request.process_pid is not None and request.process_pid != target.pid:
            raise ValueError("进程不属于所选应用")
        app = (await self.app_metadata(device, request.app_id)).app
        if request.app_name_override:
            app = app.model_copy(update={"name": request.app_name_override, "name_source": "override"})
        if "cpu" in request.groups and not device.cpu_core_count:
            try:
                hardware = (await self.adapter.get_device_hardware_info(device)).get("hardware") or {}
                device.cpu_core_count = hardware.get("numberOfPhysicalCpus") or hardware.get("numberOfCpus")
            except Exception:
                pass
        return CapturePlan(
            device=device,
            app=app,
            target=target,
            definitions=[d for c in selected for d in c.definitions],
            intervals_ms={"sysmon": self.settings.sysmon_interval_ms},
        )

    async def create_collector(self, plan):
        return IOSCollector(plan, self.adapter, self.settings)
