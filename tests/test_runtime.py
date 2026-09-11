from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from canary.adapters.adb import AdbClient, CompletedAdbCommand
from canary.adapters.android import AndroidProvider
from canary.adapters.ios import IOSProvider
from canary.adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
from canary.app import create_app
from canary.settings import Settings


@pytest.mark.parametrize("legacy_switch", [None, "1"])
def test_default_startup_uses_real_providers_without_inventing_devices(tmp_path, monkeypatch, legacy_switch):
    """Only device I/O is replaced; the public app factory wires real providers."""
    if legacy_switch is None:
        monkeypatch.delenv("CANARY_MOCK", raising=False)
    else:
        monkeypatch.setenv("CANARY_MOCK", legacy_switch)
    monkeypatch.setattr("canary.adapters.android.discover_tool", lambda *args: "/test/adb")
    monkeypatch.setattr(Pymobiledevice3CliAdapter, "list_devices", AsyncMock(return_value=[]))
    monkeypatch.setattr(Pymobiledevice3CliAdapter, "tunneld_running", AsyncMock(return_value=False))
    monkeypatch.setattr(AdbClient, "run", AsyncMock(return_value=CompletedAdbCommand("List of devices attached\n", "", 0, 0)))

    with TestClient(create_app(Settings.from_env(tmp_path))) as client:
        runtime = client.app.state.runtime
        assert type(runtime.adapter) is Pymobiledevice3CliAdapter
        ios, android = runtime.sessions.registry.providers
        assert type(ios) is IOSProvider
        assert ios.adapter is runtime.adapter
        assert type(android) is AndroidProvider
        assert type(android.adb) is AdbClient
        response = client.get("/api/devices?refresh=true")
        assert response.status_code == 200
        assert response.json()["devices"] == []
        assert {p["platform"] for p in response.json()["providers"]} == {"ios", "android"}
        assert client.get("/api/bootstrap").json()["adapter_mode"] == "pymobiledevice3"
