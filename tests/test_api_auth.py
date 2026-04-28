from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.settings import Settings
from helpers import env_vars


class ApiAuthTests(unittest.TestCase):
    """Tests for the optional API Token authentication middleware."""

    def _make_client_with_token(self, temp_dir: Path, token: str) -> TestClient:
        with env_vars(CANARY_MOCK="1", CANARY_API_TOKEN=token):
            settings = Settings.from_env(temp_dir)
        app = create_app(settings)
        return TestClient(app)

    def test_no_token_configured_allows_all_requests(self):
        """When CANARY_API_TOKEN is not set, all requests pass."""
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                # Ensure API_TOKEN is NOT set
                os.environ.pop("CANARY_API_TOKEN", None)
                settings = Settings.from_env(Path(temp_dir))
            app = create_app(settings)
            with TestClient(app) as client:
                resp = client.get("/api/devices")
                self.assertEqual(resp.status_code, 200)

    def test_token_configured_rejects_unauthenticated_api_call(self):
        """When token is set, API calls without token get 401."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "test-secret-123")
            with client:
                resp = client.get("/api/devices")
                self.assertEqual(resp.status_code, 401)

    def test_token_configured_accepts_bearer_auth(self):
        """When token is set, Bearer auth with correct token works."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "test-secret-123")
            with client:
                resp = client.get(
                    "/api/devices",
                    headers={"Authorization": "Bearer test-secret-123"},
                )
                self.assertEqual(resp.status_code, 200)

    def test_token_configured_accepts_query_param(self):
        """When token is set, ?token=xxx query parameter works."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "test-secret-123")
            with client:
                resp = client.get("/api/devices?token=test-secret-123")
                self.assertEqual(resp.status_code, 200)

    def test_token_configured_allows_health_endpoint(self):
        """Health endpoint is always accessible even with token configured."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "test-secret-123")
            with client:
                resp = client.get("/api/health")
                self.assertEqual(resp.status_code, 200)

    def test_token_configured_allows_index_page(self):
        """Index HTML page is always accessible even with token configured."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "test-secret-123")
            with client:
                resp = client.get("/")
                self.assertEqual(resp.status_code, 200)

    def test_wrong_token_is_rejected(self):
        """Wrong token returns 401."""
        with tempfile.TemporaryDirectory() as temp_dir:
            client = self._make_client_with_token(Path(temp_dir), "correct-token")
            with client:
                resp = client.get(
                    "/api/devices",
                    headers={"Authorization": "Bearer wrong-token"},
                )
                self.assertEqual(resp.status_code, 401)
