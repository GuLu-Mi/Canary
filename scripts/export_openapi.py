from __future__ import annotations

import json
import os
from pathlib import Path

from canary.app import create_app
from canary.settings import Settings


def main() -> None:
    os.environ.setdefault("CANARY_MOCK", "1")
    repo_root = Path(__file__).resolve().parents[1]
    app = create_app(Settings.from_env(repo_root))
    print(json.dumps(app.openapi(), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
