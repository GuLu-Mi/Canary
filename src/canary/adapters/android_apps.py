from __future__ import annotations
import asyncio
import base64
import json
import logging
import time
from pathlib import Path
import re
import shlex
import zipfile
import tempfile
from ..schemas import AppInfo, AppListResponse, AppMetadataResponse, DeviceInfo
from .adb import AdbClient, checked, validate_package, discover_tool


def parse_packages(text: str, user_id: int) -> list[AppInfo]:
    apps = []
    for line in text.splitlines():
        match = re.match(r"package:([^\s]+)(.*)", line)
        if not match:
            continue
        package = match[1].rsplit("=", 1)[-1]
        try:
            validate_package(package)
        except ValueError:
            continue
        uid = re.search(r"\buid:(\d+)", match[2])
        version = re.search(r"\bversionCode:(\S+)", match[2])
        apps.append(
            AppInfo(
                app_id=package,
                name=package,
                name_source="package_fallback",
                user_id=user_id,
                uid=int(uid[1]) if uid else None,
                version=version[1] if version else None,
            )
        )
    return sorted(apps, key=lambda a: a.app_id)


def parse_aapt_label(text: str, locale: str = "") -> str | None:
    normalized = locale.replace("_", "-")
    candidates = [normalized, normalized.split("-")[0]] if normalized else []
    for suffix in [*candidates, ""]:
        key = "application-label" + ("-" + suffix if suffix else "")
        match = re.search(r"^" + re.escape(key) + r":'(.*)'$", text, re.M)
        if match and match[1].strip():
            return match[1].strip()[:200]
    return None


class AndroidAppCatalog:
    METADATA_TIMEOUT_SEC = 30
    CACHE_LIMIT = 8192
    FAILURE_RETRY_SEC = 300

    def __init__(self, settings, adb: AdbClient, serial_for):
        self.adb = adb
        self.serial_for = serial_for
        self.aapt2 = discover_tool("aapt2", getattr(settings, "aapt2_path", None))
        self._lock = asyncio.Lock()
        self._cache = {}
        self._failures = {}
        self._tasks = {}
        self._pending = {}
        self._closed = False
        self._resource_tools_missing = set()
        data_dir = getattr(settings, "data_dir", None)
        self._cache_path = Path(data_dir) / "android-app-labels.json" if data_dir else None
        self._load_cache()

    def _load_cache(self):
        if not self._cache_path:
            return
        try:
            if self._cache_path.stat().st_size > 4 * 1024 * 1024:
                return
            records = json.loads(self._cache_path.read_text(encoding="utf-8"))
            if not isinstance(records, list):
                return
            for record in records[-self.CACHE_LIMIT :]:
                if not isinstance(record, list) or len(record) != 7:
                    continue
                device, user, package, version, uid, locale, label = record
                if not isinstance(device, str) or not isinstance(user, int) or not isinstance(package, str):
                    continue
                if version is not None and not isinstance(version, str):
                    continue
                if uid is not None and not isinstance(uid, int):
                    continue
                if not isinstance(locale, str) or not isinstance(label, str) or not label.strip():
                    continue
                validate_package(package)
                self._cache[(device, user, package, version, uid, locale)] = label[:200]
        except (OSError, ValueError, TypeError):
            return

    def _save_cache(self):
        if not self._cache_path:
            return
        temporary = None
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self._cache_path.parent, delete=False) as output:
                temporary = Path(output.name)
                json.dump([[*key, value] for key, value in self._cache.items()], output, ensure_ascii=False)
            temporary.replace(self._cache_path)
        except OSError:
            logging.getLogger(__name__).debug("Could not save Android application labels", exc_info=True)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    @staticmethod
    def _key(device, app, locale):
        return (device.device_id, app.user_id, app.app_id, app.version, app.uid, locale)

    def _named(self, device, app, locale):
        label = self._cache.get(self._key(device, app, locale))
        return app.model_copy(update={"name": label, "name_source": "apk"}) if label else app

    async def _packages(self, device: DeviceInfo) -> AppListResponse:
        serial = self.serial_for(device)
        user = int(checked(await self.adb.shell(serial, ["am", "get-current-user"])).strip())
        output = checked(await self.adb.shell(serial, ["pm", "list", "packages", "--user", str(user), "-U", "--show-versioncode"]))
        return AppListResponse(apps=parse_packages(output, user), user_id=user)

    async def _locale(self, device):
        return checked(await self.adb.shell(self.serial_for(device), ["getprop", "persist.sys.locale"])).strip()

    async def list_apps(self, device: DeviceInfo, *, enrich_names: bool = False) -> AppListResponse:
        listing = await self._packages(device)
        if enrich_names:
            listing = listing.model_copy(update={"apps": await self._visible_apps(device, listing)})
        # Locale lookup is cheap and prevents serving the previous language's labels.
        # Failure to read it must not make the installed app list unavailable.
        try:
            locale = await self._locale(device) if self.aapt2 or self._cache else ""
        except (OSError, RuntimeError, ValueError):
            locale = ""
        apps = [self._named(device, app, locale) for app in listing.apps]
        if enrich_names and self.aapt2 and not self._closed:
            self._pending[device.device_id] = (device, listing.apps, locale)
            if not self.names_loading(device.device_id) and any(self._needs_label(device, app, locale) for app in listing.apps):
                self._tasks[device.device_id] = asyncio.create_task(self._enrich(device.device_id))
        return listing.model_copy(update={"apps": apps})

    async def _visible_apps(self, device, listing):
        serial = self.serial_for(device)
        try:
            output = checked(
                await self.adb.shell(
                    serial,
                    [
                        "cmd",
                        "package",
                        "query-activities",
                        "--brief",
                        "--components",
                        "--user",
                        str(listing.user_id),
                        "-a",
                        "android.intent.action.MAIN",
                        "-c",
                        "android.intent.category.LAUNCHER",
                    ],
                    timeout_sec=3,
                )
            )
            packages = set(re.findall(r"^([A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+)/\S+$", output, re.M))
            if packages:
                return [app for app in listing.apps if app.app_id in packages]
        except (OSError, RuntimeError, ValueError):
            pass
        try:
            output = checked(await self.adb.shell(serial, ["pm", "list", "packages", "--user", str(listing.user_id), "-3"]))
            packages = {app.app_id for app in parse_packages(output, listing.user_id)}
            if packages:
                return [app for app in listing.apps if app.app_id in packages]
        except (OSError, RuntimeError, ValueError):
            pass
        # If an old/limited shell cannot enumerate launcher or third-party apps,
        # retaining the complete list keeps selection possible.
        return listing.apps

    async def pause_names(self, device_id: str):
        task = self._tasks.get(device_id)
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if self._tasks.get(device_id) is task:
                self._tasks.pop(device_id, None)

    def names_loading(self, device_id: str) -> bool:
        task = self._tasks.get(device_id)
        return task is not None and not task.done()

    def _needs_label(self, device, app, locale):
        key = self._key(device, app, locale)
        return key not in self._cache and self._failures.get(key, 0) <= time.monotonic()

    async def _enrich(self, device_id):
        try:
            while not self._closed:
                device, apps, locale = self._pending[device_id]
                app = next((app for app in apps if self._needs_label(device, app, locale)), None)
                if app is None:
                    break
                key = self._key(device, app, locale)
                try:
                    async with asyncio.timeout(self.METADATA_TIMEOUT_SEC):
                        async with self._lock:
                            if not self._needs_label(device, app, locale):
                                continue
                            label = await self._extract_label(self.serial_for(device), app, locale)
                            self._remember(key, label)
                except (OSError, RuntimeError, ValueError, TimeoutError):
                    if len(self._failures) >= self.CACHE_LIMIT:
                        self._failures.pop(next(iter(self._failures)))
                    self._failures[key] = time.monotonic() + self.FAILURE_RETRY_SEC
                # A foreground metadata request can acquire the lock between apps.
                await asyncio.sleep(0)
        finally:
            self._save_cache()
            self._pending.pop(device_id, None)

    def _remember(self, key, label):
        if len(self._cache) >= self.CACHE_LIMIT and key not in self._cache:
            self._cache.pop(next(iter(self._cache)))
        self._cache[key] = label
        self._failures.pop(key, None)

    async def close(self):
        self._closed = True
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._pending.clear()
        self._save_cache()

    async def metadata(self, device, app_id, user_id=None):
        validate_package(app_id)
        try:
            async with asyncio.timeout(self.METADATA_TIMEOUT_SEC):
                return await self._metadata(device, app_id, user_id)
        except TimeoutError:
            return AppMetadataResponse(
                app=AppInfo(app_id=app_id, name=app_id, name_source="package_fallback", user_id=user_id),
                state="unavailable",
                message="应用名称读取超时，可填写显示名称后继续采集",
            )

    async def _metadata(self, device: DeviceInfo, app_id: str, user_id: int | None = None) -> AppMetadataResponse:
        listing = await self.list_apps(device)
        if user_id is not None and listing.user_id != user_id:
            raise ValueError("Select the current Android user")
        app = next((x for x in listing.apps if x.app_id == app_id), None)
        if app is None:
            raise ValueError("Application is not installed for the current user")
        if app.name_source == "apk":
            return AppMetadataResponse(app=app, state="ready")
        if not self.aapt2:
            return AppMetadataResponse(app=app, state="unavailable", message="Install AAPT2 or enter a display name")
        async with self._lock:
            refreshed = await self._packages(device)
            if refreshed.user_id != listing.user_id:
                raise ValueError("Android user changed while waiting for metadata")
            app = next((x for x in refreshed.apps if x.app_id == app_id), None)
            if app is None:
                raise ValueError("Application changed while waiting for metadata")
            try:
                locale = await self._locale(device)
                key = self._key(device, app, locale)
                if key in self._cache:
                    return AppMetadataResponse(app=self._named(device, app, locale), state="ready")
                label = await self._extract_label(self.serial_for(device), app, locale)
                latest = await self._packages(device)
                current = next((x for x in latest.apps if x.app_id == app_id), None)
                if latest.user_id != refreshed.user_id or current is None or (current.uid, current.version) != (app.uid, app.version):
                    raise ValueError("应用身份已改变，请重新选择应用")
                self._remember(key, label)
                self._save_cache()
                return AppMetadataResponse(app=self._named(device, app, locale), state="ready")
            except (OSError, RuntimeError, ValueError, TimeoutError) as exc:
                return AppMetadataResponse(app=app, state="unavailable", message=str(exc))

    async def _extract_label(self, serial: str, app: AppInfo, locale: str) -> str:
        output = checked(await self.adb.shell(serial, ["pm", "path", "--user", str(app.user_id), app.app_id]))
        paths = [line[8:] for line in output.splitlines() if line.startswith("package:")]
        apk = next((p for p in paths if p.endswith("/base.apk")), paths[0] if paths else None)
        if not apk or not apk.startswith("/"):
            raise ValueError("APK path unavailable")
        with tempfile.TemporaryDirectory(prefix="canary-apk-") as temp:
            path = Path(temp) / "base.apk"
            if serial not in self._resource_tools_missing:
                try:
                    await self._resource_apk(serial, apk, path)
                    return await self._aapt_label(path, locale)
                except (OSError, RuntimeError, ValueError):
                    # Older devices may lack unzip/base64 or expose resources that
                    # aapt2 cannot decode without the complete APK.
                    pass
            await self._pull_apk(serial, apk, path)
            return await self._aapt_label(path, locale)

    async def _resource_apk(self, serial: str, apk: str, path: Path):
        # Extract on the phone to stdout only: no helper APK, device files or app
        # state are changed, and classes/assets never cross the ADB connection.
        with zipfile.ZipFile(path, "w") as archive:
            for name, limit in (("AndroidManifest.xml", 4 * 1024 * 1024), ("resources.arsc", 32 * 1024 * 1024)):
                command = shlex.join(["unzip", "-p", apk, name]) + " | base64"
                result = await self.adb.shell(serial, ["sh", "-c", command], timeout_sec=8, max_bytes=limit * 3 // 2)
                if "not found" in result.stderr.lower() and ("unzip" in result.stderr or "base64" in result.stderr):
                    self._resource_tools_missing.add(serial)
                encoded = checked(result)
                data = base64.b64decode("".join(encoded.split()), validate=True)
                if len(data) > limit:
                    raise ValueError("APK resource exceeds extraction limit")
                if not data and name == "AndroidManifest.xml":
                    raise ValueError("APK manifest extraction unavailable")
                if data:
                    archive.writestr(name, data)

    async def _aapt_label(self, path: Path, locale: str) -> str:
        tool = AdbClient(self.aapt2)
        result = checked(await tool.run(None, ["dump", "badging", str(path)], timeout_sec=8, max_bytes=2_000_000))
        label = parse_aapt_label(result, locale)
        if not label:
            raise ValueError("APK has no application label")
        return label

    async def _pull_apk(self, serial: str, apk: str, path: Path):
        size = int(checked(await self.adb.shell(serial, ["stat", "-c", "%s", apk])).strip())
        if size > 256 * 1024 * 1024:
            raise ValueError("APK exceeds 256 MiB")
        pull = asyncio.create_task(self.adb.run(serial, ["pull", apk, str(path)], timeout_sec=20, max_bytes=65536))
        try:
            while not pull.done():
                if path.exists() and path.stat().st_size > 256 * 1024 * 1024:
                    raise ValueError("APK exceeds 256 MiB")
                await asyncio.sleep(0.05)
            checked(await pull)
        finally:
            if not pull.done():
                pull.cancel()
            await asyncio.gather(pull, return_exceptions=True)
        if path.stat().st_size > 256 * 1024 * 1024:
            raise ValueError("APK exceeds 256 MiB")
