from unittest.mock import patch

from dotenv import dotenv_values

from canary import cli
from canary.settings import Settings


def default_input(prompt):
    return ""


def test_wizard_writes_usable_local_configuration(tmp_path):
    with patch.object(cli, "DEFAULT_BASE_DIR", tmp_path), patch("builtins.input", side_effect=default_input):
        cli.main()
    env_file = tmp_path / ".env"
    assert env_file.exists()
    assert dotenv_values(env_file) == {"CANARY_HOST": "127.0.0.1", "CANARY_PORT": "18000"}
    with patch.dict("os.environ", {}, clear=True):
        settings = Settings.from_env(tmp_path)
    assert settings.host == "127.0.0.1"
    assert settings.port == 18000


def test_wizard_respects_declined_overwrite(tmp_path):
    env_file = tmp_path / ".env"
    original = "CANARY_PORT=8123\nCANARY_API_TOKEN=keep-local-token\n"
    env_file.write_text(original)

    def answer(prompt):
        return "n" if "Overwrite" in prompt else default_input(prompt)

    with patch.object(cli, "DEFAULT_BASE_DIR", tmp_path), patch("builtins.input", side_effect=answer):
        cli.main()
    assert env_file.read_text() == original
