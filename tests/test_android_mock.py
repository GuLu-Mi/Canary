import asyncio
from types import SimpleNamespace


def test_mock_android_capture_does_not_construct_adb(monkeypatch):
    from canary.adapters import adb

    def forbidden(*args, **kwargs):
        raise AssertionError("Mock must not create ADB")

    monkeypatch.setattr(adb.AdbClient, "__init__", forbidden)
    from canary.adapters.android_mock import MockAndroidProvider
    from canary.schemas import CaptureRequest

    async def run():
        provider = MockAndroidProvider(SimpleNamespace())
        devices = await provider.discover()
        assert devices[0].raw["mock"] is True
        listing = await provider.list_apps(devices[0])
        request = CaptureRequest(
            device_id=devices[0].device_id,
            app_id=listing.apps[0].app_id,
            groups=["cpu", "memory", "fps", "network"],
        )
        plan = await provider.preflight(request)
        collector = await provider.create_collector(plan)
        samples = []
        async for event in collector.events():
            if event.kind == "sample":
                samples.append(event)
            if len(samples) >= len(plan.definitions):
                await collector.stop()
                break
        assert {s.metric_id for s in samples} == {d.metric_id for d in plan.definitions}
        fps = [s for s in samples if s.metric_id == "android_screen_fps"]
        assert len(fps) == 1 and fps[0].value == 60

    asyncio.run(run())


def test_android_mock_api_advertises_and_records_only_screen_fps(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from canary.app import create_app
    from canary.settings import Settings
    from helpers import wait_for_condition

    monkeypatch.setenv("CANARY_MOCK", "1")
    monkeypatch.setenv("CANARY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CANARY_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.delenv("CANARY_API_TOKEN", raising=False)
    with TestClient(create_app(Settings.from_env(tmp_path))) as client:
        devices = client.get("/api/devices").json()["devices"]
        device = next(d for d in devices if d["platform"] == "android")
        app = client.get(f"/api/devices/{device['device_id']}/apps").json()["apps"][0]
        request = {"device_id": device["device_id"], "app_id": app["app_id"], "groups": ["fps"], "duration_sec": 1}
        caps = client.get(f"/api/devices/{device['device_id']}/capabilities", params={"app_id": app["app_id"]}).json()
        assert "layers" not in caps
        fps = [c for c in caps["capabilities"] if c["group"] == "fps"]
        assert len(fps) == 1 and fps[0]["state"] == "available"
        assert [d["metric_id"] for d in fps[0]["definitions"]] == ["android_screen_fps"]
        for old_option in [{"layer_id": "app/.Main#1"}, {"source_choices": {"fps": "android.gfxinfo"}}]:
            response = client.post("/api/sessions", json={**request, **old_option})
            assert response.status_code == 422
        assert client.get("/api/sessions").json() == []
        response = client.post("/api/sessions", json=request)
        assert response.status_code == 200
        session = response.json()
        assert "layer_id" not in session["target"]
        wait_for_condition(lambda: client.get(f"/api/sessions/{session['id']}").json()["session"]["status"] == "finished")
        detail = client.get(f"/api/sessions/{session['id']}").json()
        assert set(detail["metrics"]) == {"android_screen_fps"}
        assert detail["metrics"]["android_screen_fps"]
        assert all(point["value"] == 60 for point in detail["metrics"]["android_screen_fps"])


def test_mock_screen_fps_remains_available_without_an_application_process():
    from canary.adapters.android_mock import MockAndroidProvider
    from canary.schemas import CaptureRequest

    class NotRunningProvider(MockAndroidProvider):
        async def processes(self, device, app):
            return []

    async def run():
        provider = NotRunningProvider(SimpleNamespace())
        device = (await provider.discover())[0]
        app = (await provider.list_apps(device)).apps[0]
        caps = await provider.capabilities(device, app.app_id)
        fps = [c for c in caps.capabilities if c.group == "fps"]
        assert len(fps) == 1 and fps[0].state == "available"
        assert fps[0].definitions[0].metric_id == "android_screen_fps"
        assert fps[0].definitions[0].scope == "device"
        assert "layers" not in caps.model_dump()
        plan = await provider.preflight(CaptureRequest(device_id=device.device_id, app_id=app.app_id, groups=["fps"]))
        assert plan.target.pid == 0
        collector = await provider.create_collector(plan)
        async for event in collector.events():
            if event.kind == "sample":
                assert event.metric_id == "android_screen_fps" and event.value == 60
                await collector.stop()
                break

    asyncio.run(run())
