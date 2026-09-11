from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from canary.app import create_app
from canary.settings import Settings


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="canary-openapi-") as directory:
        root = Path(directory)
        with patch.dict(os.environ, {
            "CANARY_DATA_DIR": str(root / "data"),
            "CANARY_ARTIFACTS_DIR": str(root / "artifacts"),
        }):
            settings = Settings.from_env(root)
        app = create_app(settings)
        print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
