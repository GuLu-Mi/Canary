def test_package_listing_preserves_current_user_and_uid():
    from canary.adapters.android_apps import parse_packages, parse_aapt_label

    apps = parse_packages("package:com.example.app versionCode:42 uid:1010537\n", 10)
    assert apps[0].user_id == 10 and apps[0].uid == 1010537 and apps[0].version == "42"
    assert apps[0].name_source == "package_fallback"
    assert parse_aapt_label("application-label:'App Name'\n") == "App Name"


def test_metadata_deduplicates_label_work_and_removes_apk(tmp_path, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from canary.schemas import DeviceInfo
    from canary.adapters.android_apps import AndroidAppCatalog
    from canary.adapters.adb import CompletedAdbCommand, AdbClient

    calls = []
    paths = []

    class Adb:
        async def shell(self, serial, args, **kw):
            if args == ["am", "get-current-user"]:
                text = "10"
            elif args[:3] == ["pm", "list", "packages"]:
                text = "package:com.example.app versionCode:42 uid:1010537"
            elif args[0] == "getprop":
                text = "en-US"
            elif args[:2] == ["pm", "path"]:
                text = "package:/data/app/example/base.apk"
            elif args[0] == "sh":
                return CompletedAdbCommand("", "unzip: not found", 127, 0)
            elif args[0] == "stat":
                text = "8"
            else:
                raise AssertionError(args)
            return CompletedAdbCommand(text, "", 0, 0)

        async def run(self, serial, args, **kw):
            paths.append(args[-1])
            Path(args[-1]).write_bytes(b"apk")
            return CompletedAdbCommand("", "", 0, 0)

    from pathlib import Path

    async def aapt(self, serial, args, **kw):
        calls.append(args)
        return CompletedAdbCommand("application-label:'Name'", "", 0, 0)

    monkeypatch.setattr(AdbClient, "run", aapt)
    catalog = AndroidAppCatalog(SimpleNamespace(aapt2_path=None), Adb(), lambda _: "serial")
    catalog.aapt2 = "/fake/aapt2"
    d = DeviceInfo(device_id="test", platform="android", name="Test", state="ready")

    async def run():
        result = await asyncio.gather(
            catalog.metadata(d, "com.example.app", 10),
            catalog.metadata(d, "com.example.app", 10),
        )
        assert all(r.app.name == "Name" for r in result)

    asyncio.run(run())
    assert len(calls) == 1 and all(not Path(p).exists() for p in paths)


def test_metadata_oversized_apk_never_pulls():
    import asyncio
    from types import SimpleNamespace
    from canary.schemas import DeviceInfo
    from canary.adapters.android_apps import AndroidAppCatalog
    from canary.adapters.adb import CompletedAdbCommand

    class Adb:
        async def shell(self, serial, args, **kw):
            text = (
                "0"
                if args[0] == "am"
                else (
                    "package:com.example.app versionCode:1 uid:10001"
                    if args[1:3] == ["list", "packages"]
                    else ("package:/data/base.apk" if args[0] == "pm" else (str(256 * 1024 * 1024 + 1) if args[0] == "stat" else "en-US"))
                )
            )
            return CompletedAdbCommand(text, "", 0, 0)

        async def run(self, *args, **kwargs):
            raise AssertionError("Oversized APK must not be pulled")

    c = AndroidAppCatalog(SimpleNamespace(aapt2_path=None), Adb(), lambda _: "serial")
    c.aapt2 = "/fake/aapt2"
    d = DeviceInfo(device_id="test", platform="android", name="Test", state="ready")
    r = asyncio.run(c.metadata(d, "com.example.app", 0))
    assert r.state == "unavailable" and "256" in r.message


class ListingAdb:
    """The shell boundary is external; catalog scheduling and cache stay real."""

    def __init__(self):
        self.locale = "en-US"
        self.packages = "package:com.example.alpha versionCode:1 uid:10001\npackage:com.example.beta versionCode:1 uid:10002"

    async def shell(self, serial, args, **kwargs):
        from canary.adapters.adb import CompletedAdbCommand

        if args == ["am", "get-current-user"]:
            text = "0"
        elif args[:3] == ["pm", "list", "packages"]:
            text = self.packages
        elif args[:3] == ["cmd", "package", "query-activities"]:
            text = "\n".join(line.split()[0][8:] + "/.MainActivity" for line in self.packages.splitlines())
        elif args == ["getprop", "persist.sys.locale"]:
            text = self.locale
        else:
            raise AssertionError(args)
        return CompletedAdbCommand(text, "", 0, 0)


def named_catalog(monkeypatch, adb=None):
    from types import SimpleNamespace
    from canary.adapters.android_apps import AndroidAppCatalog
    from canary.schemas import DeviceInfo

    monkeypatch.setattr("canary.adapters.android_apps.discover_tool", lambda *_: "/fake/aapt2")
    catalog = AndroidAppCatalog(SimpleNamespace(aapt2_path=None), adb or ListingAdb(), lambda _: "serial")
    device = DeviceInfo(device_id="test", platform="android", name="Test", state="ready")
    return catalog, device


def test_listing_returns_before_labels_finish_and_eventually_enriches_every_option(monkeypatch):
    import asyncio

    async def run():
        catalog, device = named_catalog(monkeypatch)
        release = asyncio.Event()
        started = asyncio.Event()

        async def extract(serial, app, locale):
            started.set()
            await release.wait()
            return {"com.example.alpha": "Alpha App", "com.example.beta": "Beta App"}[app.app_id]

        monkeypatch.setattr(catalog, "_extract_label", extract, raising=False)
        try:
            listing = await asyncio.wait_for(catalog.list_apps(device, enrich_names=True), 0.2)
            assert [app.name_source for app in listing.apps] == ["package_fallback", "package_fallback"]
            assert catalog.names_loading(device.device_id)
            await asyncio.wait_for(started.wait(), 0.2)
            release.set()
            async with asyncio.timeout(1):
                while catalog.names_loading(device.device_id):
                    await asyncio.sleep(0)
            listing = await catalog.list_apps(device, enrich_names=True)
            assert [app.name for app in listing.apps] == ["Alpha App", "Beta App"]
            assert all(app.name_source == "apk" for app in listing.apps)
            assert not catalog.names_loading(device.device_id)
        finally:
            await catalog.close()

    asyncio.run(run())


def test_listing_reuses_metadata_cache_and_invalidates_version_uid_and_locale(monkeypatch):
    import asyncio

    async def run():
        adb = ListingAdb()
        adb.packages = "package:com.example.alpha versionCode:1 uid:10001"
        catalog, device = named_catalog(monkeypatch, adb)
        labels = iter(["Alpha One", "Alpha Two", "Alpha Reinstalled", "阿尔法"])

        async def extract(serial, app, locale):
            return next(labels)

        monkeypatch.setattr(catalog, "_extract_label", extract, raising=False)
        try:
            assert (await catalog.metadata(device, "com.example.alpha", 0)).app.name == "Alpha One"
            assert (await catalog.list_apps(device, enrich_names=True)).apps[0].name == "Alpha One"
            adb.packages = "package:com.example.alpha versionCode:2 uid:10001"
            assert (await catalog.list_apps(device, enrich_names=True)).apps[0].name_source == "package_fallback"
            assert (await catalog.metadata(device, "com.example.alpha", 0)).app.name == "Alpha Two"
            adb.packages = "package:com.example.alpha versionCode:2 uid:10003"
            assert (await catalog.metadata(device, "com.example.alpha", 0)).app.name == "Alpha Reinstalled"
            adb.locale = "zh-CN"
            assert (await catalog.list_apps(device, enrich_names=True)).apps[0].name_source == "package_fallback"
            assert (await catalog.metadata(device, "com.example.alpha", 0)).app.name == "阿尔法"
        finally:
            await catalog.close()

    asyncio.run(run())


def test_failed_background_labels_are_backed_off_and_close_cancels_extraction(monkeypatch):
    import asyncio

    async def run():
        catalog, device = named_catalog(monkeypatch)
        started = asyncio.Event()
        cancelled = asyncio.Event()
        attempts = []

        async def extract(serial, app, locale):
            attempts.append(app.app_id)
            if app.app_id == "com.example.alpha":
                raise RuntimeError("Unreadable APK")
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        monkeypatch.setattr(catalog, "_extract_label", extract, raising=False)
        await catalog.list_apps(device, enrich_names=True)
        await asyncio.wait_for(started.wait(), 1)
        for _ in range(3):
            await catalog.list_apps(device, enrich_names=True)
        await catalog.close()
        assert cancelled.is_set()
        assert attempts == ["com.example.alpha", "com.example.beta"]
        assert not catalog.names_loading(device.device_id)
        await catalog.list_apps(device, enrich_names=True)
        assert not catalog.names_loading(device.device_id)

    asyncio.run(run())


def test_missing_aapt2_keeps_apps_selectable_without_background_tasks(monkeypatch):
    import asyncio

    async def run():
        catalog, device = named_catalog(monkeypatch)
        catalog.aapt2 = None
        listing = await catalog.list_apps(device, enrich_names=True)
        assert len(listing.apps) == 2
        assert not catalog.names_loading(device.device_id)
        response = await catalog.metadata(device, listing.apps[0].app_id, 0)
        assert response.state == "unavailable"
        assert "AAPT2" in response.message
        await catalog.close()

    asyncio.run(run())


def test_metadata_labels_survive_catalog_restart(monkeypatch, tmp_path):
    import asyncio
    from types import SimpleNamespace
    from canary.adapters.android_apps import AndroidAppCatalog

    async def run():
        catalog, device = named_catalog(monkeypatch)
        settings = SimpleNamespace(aapt2_path=None, data_dir=tmp_path)
        catalog = AndroidAppCatalog(settings, ListingAdb(), lambda _: "serial")

        async def extract(serial, app, locale):
            return "Saved Label"

        monkeypatch.setattr(catalog, "_extract_label", extract, raising=False)
        response = await catalog.metadata(device, "com.example.alpha", 0)
        assert response.app.name == "Saved Label"
        await catalog.close()
        restored = AndroidAppCatalog(settings, ListingAdb(), lambda _: "serial")
        listing = await restored.list_apps(device)
        assert listing.apps[0].name == "Saved Label"
        assert listing.apps[0].name_source == "apk"
        assert not restored.names_loading(device.device_id)
        await restored.close()

    asyncio.run(run())


def test_internal_listing_does_not_start_label_extraction(monkeypatch):
    import asyncio

    async def run():
        catalog, device = named_catalog(monkeypatch)
        listing = await catalog.list_apps(device)
        assert len(listing.apps) == 2
        assert not catalog.names_loading(device.device_id)
        await catalog.close()

    asyncio.run(run())


def test_labels_use_only_apk_resources_even_for_large_apps(monkeypatch):
    import asyncio
    import base64
    import zipfile
    from pathlib import Path
    from canary.adapters.adb import CompletedAdbCommand, AdbClient
    from canary.schemas import AppInfo

    class ResourceAdb(ListingAdb):
        async def shell(self, serial, args, **kwargs):
            if args[:2] == ["pm", "path"]:
                return CompletedAdbCommand("package:/data/app/test/base.apk", "", 0, 0)
            if args[0] == "sh":
                payload = b"binary manifest" if "AndroidManifest.xml" in args[-1] else b"binary resources"
                return CompletedAdbCommand(base64.b64encode(payload).decode(), "", 0, 0)
            if args[0] == "stat":
                return CompletedAdbCommand(str(1024 * 1024 * 1024), "", 0, 0)
            return await super().shell(serial, args, **kwargs)

        async def run(self, *args, **kwargs):
            raise AssertionError("Name lookup must not pull the app's code and assets")

    local_paths = []

    async def aapt(self, serial, args, **kwargs):
        local_paths.append(Path(args[-1]))
        with zipfile.ZipFile(args[-1]) as apk:
            assert set(apk.namelist()) == {"AndroidManifest.xml", "resources.arsc"}
            assert apk.read("AndroidManifest.xml") == b"binary manifest"
            assert apk.read("resources.arsc") == b"binary resources"
        return CompletedAdbCommand("application-label:'Large Application'", "", 0, 0)

    monkeypatch.setattr(AdbClient, "run", aapt)
    catalog, device = named_catalog(monkeypatch, ResourceAdb())
    app = AppInfo(app_id="com.example.alpha", name="com.example.alpha", user_id=0)
    assert asyncio.run(catalog._extract_label("serial", app, "en-US")) == "Large Application"
    assert all(not path.exists() for path in local_paths)


def test_selected_metadata_gets_label_before_remaining_background_queue(monkeypatch):
    import asyncio

    async def run():
        adb = ListingAdb()
        adb.packages += "\npackage:com.example.gamma versionCode:1 uid:10003"
        catalog, device = named_catalog(monkeypatch, adb)
        first_started = asyncio.Event()
        release_first = asyncio.Event()
        calls = []

        async def extract(serial, app, locale):
            calls.append(app.app_id)
            if app.app_id == "com.example.alpha":
                first_started.set()
                await release_first.wait()
            return app.app_id.rsplit(".", 1)[-1].title()

        monkeypatch.setattr(catalog, "_extract_label", extract)
        try:
            await catalog.list_apps(device, enrich_names=True)
            await asyncio.wait_for(first_started.wait(), 1)
            selected = asyncio.create_task(catalog.metadata(device, "com.example.gamma", 0))
            await asyncio.sleep(0)
            release_first.set()
            assert (await asyncio.wait_for(selected, 1)).app.name == "Gamma"
            assert calls[:2] == ["com.example.alpha", "com.example.gamma"]
        finally:
            await catalog.close()

    asyncio.run(run())


def test_ui_listing_only_enriches_launchable_apps_but_internal_listing_keeps_services(monkeypatch):
    import asyncio
    from canary.adapters.adb import CompletedAdbCommand

    class LauncherAdb(ListingAdb):
        async def shell(self, serial, args, **kwargs):
            if args[:3] == ["cmd", "package", "query-activities"]:
                return CompletedAdbCommand("com.example.beta/.MainActivity\ncom.example.beta/.OtherActivity", "", 0, 0)
            return await super().shell(serial, args, **kwargs)

    async def run():
        catalog, device = named_catalog(monkeypatch, LauncherAdb())
        extracted = []

        async def extract(serial, app, locale):
            extracted.append(app.app_id)
            return "Beta Application"

        monkeypatch.setattr(catalog, "_extract_label", extract)
        try:
            visible = await catalog.list_apps(device, enrich_names=True)
            assert [app.app_id for app in visible.apps] == ["com.example.beta"]
            async with asyncio.timeout(1):
                while catalog.names_loading(device.device_id):
                    await asyncio.sleep(0)
            assert extracted == ["com.example.beta"]
            internal = await catalog.list_apps(device)
            assert [app.app_id for app in internal.apps] == ["com.example.alpha", "com.example.beta"]
        finally:
            await catalog.close()

    asyncio.run(run())


def test_ui_listing_uses_third_party_apps_when_launcher_query_is_unsupported(monkeypatch):
    import asyncio
    from canary.adapters.adb import CompletedAdbCommand

    class OlderAdb(ListingAdb):
        async def shell(self, serial, args, **kwargs):
            if args[:3] == ["cmd", "package", "query-activities"]:
                return CompletedAdbCommand("", "Unknown command", 1, 0)
            if args[:3] == ["pm", "list", "packages"] and "-3" in args:
                return CompletedAdbCommand("package:com.example.alpha", "", 0, 0)
            return await super().shell(serial, args, **kwargs)

    async def run():
        catalog, device = named_catalog(monkeypatch, OlderAdb())
        try:
            visible = await catalog.list_apps(device, enrich_names=True)
            assert [app.app_id for app in visible.apps] == ["com.example.alpha"]
        finally:
            await catalog.close()

    asyncio.run(run())


def test_pausing_names_finishes_extraction_before_capture_and_allows_later_resume(monkeypatch):
    import asyncio

    async def run():
        catalog, device = named_catalog(monkeypatch)
        started = asyncio.Event()
        ended = asyncio.Event()

        async def extract(serial, app, locale):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                ended.set()

        monkeypatch.setattr(catalog, "_extract_label", extract)
        await catalog.list_apps(device, enrich_names=True)
        await asyncio.wait_for(started.wait(), 1)
        await catalog.pause_names(device.device_id)
        assert ended.is_set()
        assert not catalog.names_loading(device.device_id)
        await catalog.list_apps(device)
        assert not catalog.names_loading(device.device_id)
        await catalog.list_apps(device, enrich_names=True)
        assert catalog.names_loading(device.device_id)
        await catalog.close()

    asyncio.run(run())
