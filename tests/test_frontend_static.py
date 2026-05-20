from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.settings import Settings
from helpers import env_vars


class FrontendStaticTests(unittest.TestCase):
    def test_index_serves_spa_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/")
                self.assertEqual(response.status_code, 200)
                self.assertIn('<div id="root"', response.text)

    def test_reports_list_serves_spa_shell(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/reports")
                self.assertEqual(response.status_code, 200)
                self.assertIn('<div id="root"', response.text)

    def test_bootstrap_returns_old_template_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                app = create_app(Settings.from_env(Path(temp_dir)))
            with TestClient(app) as client:
                response = client.get("/api/bootstrap")
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertIn("app_name", data)
                self.assertIn("adapter_mode", data)
                self.assertIn("collection_enabled", data)
                self.assertIn("session_heartbeat_interval_sec", data)
