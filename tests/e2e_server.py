"""Explicit test-only server: PYTHONPATH=src .venv/bin/python tests/e2e_server.py.

Uses an isolated temporary data directory unless E2E paths are supplied.
This entrypoint and its fixtures are outside the packaged source tree.
"""

from pathlib import Path
import os
import tempfile
from unittest.mock import patch

import uvicorn

from canary.settings import Settings
from helpers import create_test_app


def main():
    with tempfile.TemporaryDirectory(prefix="canary-e2e-") as directory:
        paths = {
            "CANARY_DATA_DIR": os.getenv("CANARY_DATA_DIR", str(Path(directory) / "data")),
            "CANARY_ARTIFACTS_DIR": os.getenv("CANARY_ARTIFACTS_DIR", str(Path(directory) / "artifacts")),
        }
        with patch.dict(os.environ, paths):
            settings = Settings.from_env(Path(directory))
            uvicorn.run(create_test_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
