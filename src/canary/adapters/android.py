from __future__ import annotations
import asyncio
from datetime import datetime, timezone
import re
from ..metric_catalog import device_id_for
from ..schemas import (
    DeviceInfo,
    ProviderStatus,
    MetricDefinition,
    MetricCapability,
    CapabilityResponse,
    ProcessTarget,
    CapturePlan,
)
from .adb import AdbClient, checked, validate_package, AdbCommandError, discover_tool
from .android_apps import AndroidAppCatalog, parse_packages
from ..collectors.android_proc import (
    parse_process_stat,
    parse_total_cpu_ticks,
    parse_rss_kib,
    parse_pss_kib,
)
from ..collectors.android_network import NETWORK_COMMANDS, parse_uid_totals


def android_definitions(scope="main_process", network_source="android.netstats.uid", shared=False):
    rows = [
        (
            "android_cpu_usage",
            "cpu",
            "CPU 使用率",
            "%",
            scope,
            "android.proc.stat",
            "whole_device_percent",
            "rate",
            10,
        ),
        (
            "android_rss_mib",
            "memory",
            "常驻内存",
            "MiB",
            scope,
            "android.proc.status",
            "kib_to_mib",
            "gauge",
            30,
        ),
        (
            "android_pss_mib",
            "memory",
            "内存占用",
            "MiB",
            scope,
            "android.meminfo",
            "kib_to_mib",
            "gauge",
            20,
        ),
        (
            "android_screen_fps",
            "fps",
            "屏幕帧率",
            "FPS",
            "device",
            "android.surfaceflinger.frametimeline",
            "presented_display_frames_per_second",
            "rate",
            40,
        ),
    ]
    for index, direction in enumerate(("rx", "tx", "total")):
        rows.append(
            (
                f"android_uid_{direction}_kibps",
                "network",
                {"rx": "接收速率", "tx": "发送速率", "total": "网络速率"}[direction],
                "KiB/s",
                "shared_uid" if shared else "app_uid",
                network_source,
                "bytes_per_1024_per_second",
                "rate",
                50 + index,
            )
        )
    return {
        r[0]: MetricDefinition(
            metric_id=r[0],
            group=r[1],
            label=r[2],
            unit=r[3],
            scope=r[4],
            source=r[5],
            semantics_version=2 if r[0] == "android_cpu_usage" else 1,
            normalization=r[6],
            aggregation=r[7],
            order=r[8],
        )
        for r in rows
    }


class AndroidProvider:
    platform = "android"

    async def foreground_app(self, device):
        from .android_foreground import foreground_activity
        from .base import ForegroundAppError

        serial = self.serial_for(device)
        activity = checked(await self.adb.shell(serial, ["dumpsys", "activity", "activities"]))
        target = foreground_activity(activity)
        if target is None:
            target = foreground_activity(checked(await self.adb.shell(serial, ["dumpsys", "window"])))
        if target is None:
            raise ForegroundAppError("not_found", "no_foreground_app", "未检测到前台应用，请在手机上打开目标应用后重试")
        package, user = target
        listing = await self.list_apps(device)
        if user != listing.user_id:
            raise ForegroundAppError("unsupported", "profile_not_supported", "当前应用属于其他 Android 用户或工作资料，暂不支持采集")
        if package in {"com.android.systemui", "com.android.permissioncontroller", "com.google.android.permissioncontroller"}:
            raise ForegroundAppError("needs_action", "system_interface", "请关闭系统界面并打开目标应用后重试")
        home = checked(await self.adb.shell(serial, [
            "cmd", "package", "resolve-activity", "--brief", "--user", str(user),
            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.HOME",
        ]))
        home_packages = {line.strip().split("/", 1)[0] for line in home.splitlines() if "/" in line}
        if package in home_packages:
            raise ForegroundAppError("not_found", "home_screen", "当前显示的是手机桌面，请打开目标应用后重试")
        app = next((app for app in listing.apps if app.app_id == package), None)
        if app is None:
            raise ForegroundAppError("needs_action", "app_identity_changed", "应用身份已变化，请重新检测")
        await self._validate_app_identity(device, app)
        return app

    def __init__(self, settings, adb: AdbClient | None = None):
        self.settings = settings
        self.adb = adb or AdbClient(discover_tool("adb", getattr(settings, "adb_path", None)))
        self._serials = {}
        self._devices = {}
        self._discovery_task = None
        self.catalog = AndroidAppCatalog(settings, self.adb, self.serial_for)

    def serial_for(self, device):
        key = device.device_id if hasattr(device, "device_id") else device
        if key not in self._serials:
            raise ValueError("Unknown Android device; refresh devices")
        return self._serials[key]

    async def status(self):
        return ProviderStatus(
            platform="android",
            state="ready" if self.adb.path else "missing_dependency",
            message=None if self.adb.path else "Install Android SDK Platform Tools",
            command=self.adb.path,
        )

    async def discover(self):
        return await self.list_devices()

    async def list_devices(self):
        if not self.adb.path:
            return []
        if self._discovery_task is None or self._discovery_task.done():
            self._discovery_task = asyncio.create_task(self._discover())
        return await asyncio.shield(self._discovery_task)

    async def _discover(self):
        result = await self.adb.run(None, ["devices", "-l"])
        if result.returncode:
            raise AdbCommandError(result.stderr)
        output = result.stdout
        devices = []
        mapping = {}
        for line in output.splitlines():
            fields = line.split()
            if len(fields) < 2 or fields[1] not in (
                "device",
                "unauthorized",
                "offline",
            ):
                continue
            serial, state = fields[:2]
            key = device_id_for("android", serial)
            mapping[key] = serial
            props = {}
            user = None
            if state == "device":
                for name in (
                    "ro.product.model",
                    "ro.build.version.release",
                    "ro.build.version.sdk",
                    "ro.build.fingerprint",
                ):
                    props[name] = checked(await self.adb.shell(serial, ["getprop", name])).strip()
                user = int(checked(await self.adb.shell(serial, ["am", "get-current-user"])).strip())
            device = DeviceInfo(
                device_id=key,
                platform="android",
                name=props.get("ro.product.model") or "Android",
                model=props.get("ro.product.model"),
                os_version=props.get("ro.build.version.release"),
                api_level=(int(props["ro.build.version.sdk"]) if props.get("ro.build.version.sdk", "").isdigit() else None),
                state="ready" if state == "device" else state,
                connection_type=("usb" if any(x.startswith("usb:") for x in fields) else "adb"),
                raw={"build": props.get("ro.build.fingerprint"), "user_id": user},
            )
            devices.append(device)
        self._serials = mapping
        self._devices = {d.device_id: d for d in devices}
        return devices

    async def list_apps(self, device):
        return await self.catalog.list_apps(device)

    async def app_metadata(self, device, app_id, user_id=None):
        return await self.catalog.metadata(device, app_id, user_id)

    async def metadata(self, device, app_id, user_id=None):
        return await self.app_metadata(device, app_id, user_id)

    async def processes(self, device, app):
        if app.uid is None:
            return []
        serial = self.serial_for(device)
        text = checked(await self.adb.shell(serial, ["ps", "-A", "-o", "PID,UID,NAME"]))
        targets = []
        for line in text.splitlines()[1:]:
            fields = line.split(None, 2)
            if len(fields) != 3 or not fields[0].isdigit() or not fields[1].isdigit() or int(fields[1]) != app.uid:
                continue
            pid = int(fields[0])
            try:
                cmd = checked(await self.adb.shell(serial, ["cat", f"/proc/{pid}/cmdline"])).split("\0")[0].strip()
                if cmd != app.app_id and not cmd.startswith(app.app_id + ":"):
                    continue
                stat = parse_process_stat(checked(await self.adb.shell(serial, ["cat", f"/proc/{pid}/stat"])))
                status = checked(await self.adb.shell(serial, ["cat", f"/proc/{pid}/status"]))
                uid = re.search(r"^Uid:\s*(\d+)", status, re.M)
                if stat.pid != pid or not uid or int(uid[1]) != app.uid:
                    continue
                targets.append(
                    ProcessTarget(
                        pid=pid,
                        starttime=stat.starttime,
                        uid=app.uid,
                        process_name=cmd,
                        is_main=cmd == app.app_id,
                    )
                )
            except (RuntimeError, ValueError, IndexError):
                continue
        return targets

    async def capabilities(self, device, app_id, user_id=None, *, process_pid=None):
        validate_package(app_id)
        capabilities = []
        app = None
        targets = []
        defs = android_definitions()

        def cap(group, state, ids=(), reason=None, message=None, action=None):
            capabilities.append(
                MetricCapability(
                    group=group,
                    state=state,
                    definitions=[defs[x] for x in ids],
                    reason_code=reason,
                    message=message,
                    action=action,
                )
            )

        if device.state != "ready" or (device.api_level or 0) < 29:
            reason = device.state if device.state != "ready" else "android_api_too_old"
            for group in ("cpu", "memory", "fps", "network", "energy"):
                cap(
                    group,
                    "needs_action" if device.state != "ready" else "unsupported",
                    reason=reason,
                    action=("Authorize USB debugging and reconnect" if device.state != "ready" else None),
                )
        else:
            listing = await self.list_apps(device)
            if user_id is not None and user_id != listing.user_id:
                raise ValueError("Select the current Android user")
            user_id = listing.user_id
            app = next((a for a in listing.apps if a.app_id == app_id), None)
            if app is None:
                raise ValueError("Application is not installed for current user")
            shared = sum(a.uid == app.uid for a in listing.apps) > 1
            process_unreadable = False
            try:
                targets = await self.processes(device, app)
            except (RuntimeError, OSError, ValueError):
                process_unreadable = True
            main = [p for p in targets if p.is_main]
            target = main[0] if len(main) == 1 else (targets[0] if len(targets) == 1 else None)
            if process_pid is not None:
                selected_targets = [p for p in targets if p.pid == process_pid]
                target = selected_targets[0] if len(selected_targets) == 1 else None
            serial = self.serial_for(device)

            async def probe(args, parser):
                try:
                    return parser(checked(await self.adb.shell(serial, args)))
                except (RuntimeError, OSError, ValueError, IndexError):
                    return None

            if target:
                cpu = await probe(["cat", "/proc/stat"], parse_total_cpu_ticks)
                rss = await probe(["cat", f"/proc/{target.pid}/status"], parse_rss_kib)
                pss = await probe(
                    ["dumpsys", "meminfo", "--local", "-s", str(target.pid)],
                    parse_pss_kib,
                )
                for group, id, value in [
                    ("cpu", "android_cpu_usage", cpu),
                    ("memory", "android_rss_mib", rss),
                    ("memory", "android_pss_mib", pss),
                ]:
                    cap(
                        group,
                        "available" if value is not None else "unsupported",
                        [id],
                        reason=None if value is not None else "source_unreadable",
                    )
            else:
                for group in ("cpu", "memory"):
                    cap(
                        group,
                        "unsupported" if process_unreadable else "needs_action",
                        reason="process_unreadable" if process_unreadable else "process_ambiguous" if targets else "app_not_running",
                        message="无法读取应用进程列表" if process_unreadable else None,
                        action=None if process_unreadable else "Select the target process" if targets else "请打开目标应用",
                    )
            if (device.api_level or 0) < 31:
                cap(
                    "fps", "unsupported", ["android_screen_fps"],
                    reason="frametimeline_api_too_old",
                    message="屏幕帧率需要 Android 12（API 31）或更新版本；其他采集项仍可使用",
                )
            else:
                frame_timeline = await probe(
                    ["perfetto", "--query"],
                    lambda text: "android.surfaceflinger.frametimeline" in text,
                )
                cap(
                    "fps", "available" if frame_timeline else "unsupported", ["android_screen_fps"],
                    reason=None if frame_timeline else "frametimeline_unavailable",
                    message=(
                        "按设备屏幕实际呈现帧统计，与所选应用和窗口焦点无关"
                        if frame_timeline else "设备未提供可用的 FrameTimeline 屏幕帧率来源；其他采集项仍可使用"
                    ),
                )
            network = None
            if app.uid is not None:
                for source, args in NETWORK_COMMANDS.items():
                    totals = await probe(args, lambda text: parse_uid_totals(text, app.uid))
                    if totals is not None:
                        network = source
                        break
            defs.update(android_definitions(network_source=network or "android.netstats.uid", shared=shared))
            cap(
                "network",
                ("experimental" if network and shared else "available" if network else "unsupported"),
                [
                    "android_uid_rx_kibps",
                    "android_uid_tx_kibps",
                    "android_uid_total_kibps",
                ],
                reason=("shared_uid" if shared else None if network else "uid_map_unavailable"),
                message="Includes other packages sharing this UID" if shared else None,
            )
            cap("energy", "unsupported", reason="android_energy_not_supported")
        return CapabilityResponse(
            device_id=device.device_id,
            app_id=app_id,
            user_id=user_id,
            capabilities=capabilities,
            processes=targets,
            checked_at=datetime.now(timezone.utc).isoformat(),
            app=app,
        )

    async def preflight(self, request):
        """Validate the chosen device/app, leaving metric availability to capture."""
        device = self._devices.get(request.device_id)
        if device is None:
            raise ValueError("请刷新设备列表后重新选择设备")
        if device.state != "ready":
            raise ValueError("请解锁设备并允许 USB 调试")
        listing = await self.list_apps(device)
        app = next((a for a in listing.apps if a.app_id == request.app_id), None)
        if app is None or (request.user_id is not None and request.user_id != listing.user_id):
            raise ValueError("应用或 Android 用户身份已改变，请重新选择应用")
        try:
            targets = await self.processes(device, app)
        except (RuntimeError, OSError, ValueError):
            targets = []
        candidates = [p for p in targets if p.pid == request.process_pid] if request.process_pid else [p for p in targets if p.is_main]
        if request.process_pid and len(candidates) != 1:
            raise ValueError("指定进程已退出，请重新选择应用")
        target = candidates[0] if len(candidates) == 1 else ProcessTarget(pid=0, process_name=app.app_id, uid=app.uid)
        if target.uid != app.uid:
            raise ValueError("进程与应用身份不一致，请重新选择应用")
        shared = app.uid is not None and sum(a.uid == app.uid for a in listing.apps) > 1
        definitions = android_definitions(
            scope="main_process" if target.is_main else "selected_process", network_source="android.uid_counters", shared=shared
        )
        selected = [d for d in definitions.values() if d.group in request.groups]
        missing = set(request.groups) - {d.group for d in selected}
        if missing:
            raise ValueError("当前平台没有这些采集项：" + ", ".join(sorted(missing)))
        unavailable = {}
        if shared and not all(d.metric_id in request.experimental_metrics for d in selected if d.group == "network"):
            unavailable = {
                d.metric_id: "该应用与其他应用共用网络统计，无法单独获取当前应用的网络数据" for d in selected if d.group == "network"
            }
        if request.app_name_override:
            app = app.model_copy(update={"name": request.app_name_override, "name_source": "override"})
        await self._validate_app_identity(device, app)
        return CapturePlan(
            device=device,
            app=app,
            target=target,
            definitions=selected,
            intervals_ms={"cpu": 1000, "memory": 1000, "pss": 5000, "fps": 1000, "network": 2000},
            unavailable_metrics=unavailable,
        )

    async def _validate_app_identity(self, device, app):
        serial = self.serial_for(device)
        user = int(checked(await self.adb.shell(serial, ["am", "get-current-user"])).strip())
        if user != app.user_id:
            raise ValueError("采集目标身份已改变：Android 用户已切换，请重新选择应用")
        text = checked(
            await self.adb.shell(serial, ["pm", "list", "packages", "--user", str(user), "-U", "--show-versioncode", app.app_id])
        )
        current = next((candidate for candidate in parse_packages(text, user) if candidate.app_id == app.app_id), None)
        if current is None or (current.uid, current.version) != (app.uid, app.version):
            raise ValueError("采集目标身份已改变：应用已卸载或更新，请重新选择应用")

    async def create_collector(self, plan):
        from ..collectors.android import AndroidCollector

        async def resolve():
            choices = await self.processes(plan.device, plan.app)
            matching = [p for p in choices if p.process_name == plan.target.process_name and p.uid == plan.target.uid]
            return matching[0] if len(matching) == 1 else None

        async def validate_identity():
            await self._validate_app_identity(plan.device, plan.app)

        return AndroidCollector(
            plan,
            self.adb,
            self.serial_for(plan.device),
            resolve_target=resolve,
            validate_identity=validate_identity,
        )
