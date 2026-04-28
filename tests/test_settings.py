import os
import tempfile
import unittest
from pathlib import Path

from canary.settings import DEFAULT_BASE_DIR, Settings
from helpers import env_vars


class SettingsTests(unittest.TestCase):
    def test_default_base_dir_uses_project_root(self):
        settings = Settings.from_env()

        self.assertEqual(settings.base_dir, DEFAULT_BASE_DIR.resolve())
        self.assertEqual(settings.db_path, (DEFAULT_BASE_DIR / "data" / "platform.sqlite3").resolve())

    def test_explicit_base_dir_still_overrides_default(self):
        custom_root = Path("/tmp/ios-perf-settings-test")

        settings = Settings.from_env(custom_root)

        self.assertEqual(settings.base_dir, custom_root.resolve())
        self.assertEqual(settings.db_path, (custom_root / "data" / "platform.sqlite3").resolve())

    def test_mock_mode_from_env(self):
        """Set CANARY_MOCK=1, verify settings.mock_mode is True."""
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_MOCK="1"):
                settings = Settings.from_env(Path(temp_dir))
            self.assertTrue(settings.mock_mode)

    def test_role_from_env(self):
        """Set CANARY_ROLE=collector, verify settings.role is 'collector'."""
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_ROLE="collector"):
                settings = Settings.from_env(Path(temp_dir))
            self.assertEqual(settings.role, "collector")

    def test_invalid_role_defaults_to_standalone(self):
        """Set CANARY_ROLE=invalid, verify settings.role is 'standalone'."""
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_ROLE="invalid"):
                settings = Settings.from_env(Path(temp_dir))
            self.assertEqual(settings.role, "standalone")

    def test_api_token_from_env(self):
        """Set CANARY_API_TOKEN=secret, verify settings.api_token is 'secret'."""
        with tempfile.TemporaryDirectory() as temp_dir:
            with env_vars(CANARY_API_TOKEN="secret"):
                settings = Settings.from_env(Path(temp_dir))
            self.assertEqual(settings.api_token, "secret")

    def test_api_token_not_set_is_none(self):
        """Ensure api_token is None when not set."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Make sure the env var is not set
            old = os.environ.pop("CANARY_API_TOKEN", None)
            try:
                settings = Settings.from_env(Path(temp_dir))
                self.assertIsNone(settings.api_token)
            finally:
                if old is not None:
                    os.environ["CANARY_API_TOKEN"] = old
