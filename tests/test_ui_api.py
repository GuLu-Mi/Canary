from helpers import create_test_session
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from helpers import create_test_app
from canary.schemas import CaptureRequest
from canary.settings import Settings


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CANARY_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CANARY_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    monkeypatch.delenv("CANARY_API_TOKEN", raising=False)
    settings = Settings.from_env(tmp_path)
    settings.pymobiledevice3_python = "/Users/test/Canary Project/.venv/bin/python"
    with TestClient(create_test_app(settings)) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("platform", "python_path", "expected"),
    [
        (
            "darwin",
            "/Users/test/Canary Project/.venv/bin/python",
            "sudo '/Users/test/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld",
        ),
        (
            "linux",
            "/opt/Canary Project/.venv/bin/python",
            "sudo '/opt/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld",
        ),
        (
            "win32",
            r"C:\Canary Project\.venv\Scripts\python.exe",
            '"C:\\Canary Project\\.venv\\Scripts\\python.exe" -m pymobiledevice3 remote tunneld',
        ),
    ],
)
def test_bootstrap_provides_command_for_configured_python(client, platform, python_path, expected):
    client.app.state.runtime.settings.pymobiledevice3_python = python_path
    with patch("sys.platform", platform):
        response = client.get("/api/bootstrap")
    assert response.status_code == 200
    assert response.json().get("tunneld_command") == expected


def test_session_tunnel_preflight_uses_configured_python(client):
    device = client.get("/api/devices").json()["devices"][0]
    with patch.object(client.app.state.runtime.adapter, "tunneld_running", AsyncMock(return_value=False)):
        with patch("sys.platform", "darwin"):
            response = client.post(
                "/api/sessions",
                json={"device_id": device["device_id"], "app_id": "com.test.app", "groups": ["cpu"]},
            )
    assert response.status_code == 400
    assert response.json()["detail"].splitlines()[-1] == (
        "sudo '/Users/test/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld"
    )
    assert client.app.state.runtime.db.list_sessions() == []


def test_bootstrap_does_not_wait_for_device_discovery(client):
    # A broken or slow USB provider must not prevent loading the capture form.
    with patch.object(client.app.state.runtime.sessions, "discover", AsyncMock(side_effect=RuntimeError("USB scan stalled"))):
        response = client.get("/api/bootstrap")
    assert response.status_code == 200
    assert response.json()["app_name"] == "Canary"
    assert "tunneld_running" in response.json()
    assert client.get("/api/devices").json()["devices"]


@pytest.mark.parametrize("download", [False, True])
def test_report_renders_current_session_without_changing_saved_html(client, download):
    runtime = client.app.state.runtime
    session = create_test_session(runtime.db,
        CaptureRequest(app_id="com.example.app", device_id="test-device", session_name="Current session report", groups=["cpu"])
    )
    saved_path = runtime.settings.reports_dir / f"{session['id']}.html"
    saved_html = "<!doctype html><html><body>Outdated saved report</body></html>"
    saved_path.write_text(saved_html, encoding="utf-8")
    runtime.db.mark_session_report_ready(session["id"], str(saved_path))
    before = saved_path.stat()

    response = client.get(f"/reports/{session['id']}", params={"download": str(download).lower()})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Current session report" in response.text
    assert "Outdated saved report" not in response.text
    if download:
        assert response.headers["content-disposition"] == f'attachment; filename="canary-report-{session["id"]}.html"'
    else:
        assert "content-disposition" not in response.headers
    assert saved_path.read_text(encoding="utf-8") == saved_html
    assert saved_path.stat().st_mtime_ns == before.st_mtime_ns
    assert runtime.db.get_session_report_path(session["id"]) == str(saved_path)


@pytest.mark.parametrize("download", [False, True])
def test_unknown_report_returns_404(client, download):
    response = client.get("/reports/unknown-session", params={"download": str(download).lower()})
    assert response.status_code == 404
    assert "content-disposition" not in response.headers


def test_report_download_does_not_create_saved_report(client):
    runtime = client.app.state.runtime
    session = create_test_session(runtime.db,
        CaptureRequest(app_id="com.example.app", device_id="test-device", session_name="Unsaved session report", groups=["cpu"])
    )

    response = client.get(f"/reports/{session['id']}?download=true")

    assert response.status_code == 200
    assert response.headers.get("content-disposition") == f'attachment; filename="canary-report-{session["id"]}.html"'
    assert "Unsaved session report" in response.text
    assert list(runtime.settings.reports_dir.iterdir()) == []
    assert runtime.db.get_session(session["id"])["report_html_path"] is None
