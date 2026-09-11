import pytest
from fastapi.testclient import TestClient

from helpers import create_test_app
from helpers import make_test_settings


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/nodes"),
    ("POST", "/api/collector/heartbeat"),
    ("POST", "/api/collector/reports"),
])
@pytest.mark.parametrize("token", [None, "local-test"])
def test_distributed_routes_are_unavailable(tmp_path, method, path, token):
    settings = make_test_settings(tmp_path)
    settings.api_token = token
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with TestClient(create_test_app(settings)) as client:
        response = client.request(method, path, json={}, headers=headers)
        assert response.status_code == 404
        assert path not in client.get("/openapi.json").json()["paths"]


def test_bootstrap_describes_local_capture(tmp_path):
    with TestClient(create_test_app(make_test_settings(tmp_path))) as client:
        bootstrap = client.get("/api/bootstrap").json()
        assert set(bootstrap) == {
            "app_name", "adapter_mode", "tunneld_running", "tunneld_command", "default_metrics",
            "session_heartbeat_interval_sec", "providers",
        }
        assert bootstrap["adapter_mode"] == "test-fixture"
        assert bootstrap["default_metrics"] == ["cpu", "memory", "fps", "network", "energy"]
        assert client.get("/api/health").json() == {
            "ok": True, "adapter_mode": "test-fixture", "tunneld_running": True,
        }
        assert client.get("/api/devices").json()["devices"]
