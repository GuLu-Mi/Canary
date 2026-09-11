from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from canary.app import create_app
from canary.settings import Settings


def main() -> None:
    os.environ.setdefault("CANARY_MOCK", "1")
    repo_root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="canary-openapi-") as directory:
        settings = Settings.from_env(repo_root)
        settings.data_dir = Path(directory)
        settings.db_path = Path(directory) / "schema.sqlite3"
        settings.artifacts_dir = Path(directory) / "artifacts"
        settings.reports_dir = settings.artifacts_dir / "reports"
        settings.ensure_directories()
        app = create_app(settings)
        print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
