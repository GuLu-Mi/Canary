from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

DEFAULT_BASE_DIR = Path(__file__).resolve().parents[2]


def _read_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(slots=True)
class Settings:
    app_name: str
    host: str
    port: int
    base_dir: Path
    data_dir: Path
    artifacts_dir: Path
    db_path: Path
    reports_dir: Path
    mock_mode: bool
    device_selector_mode: str
    prefer_tunnel_for_ios17: bool
    auto_start_tunneld: bool
    sysmon_interval_ms: int
    pid_refresh_seconds: int
    session_heartbeat_interval_sec: int
    session_client_timeout_sec: int
    session_client_check_sec: int
    api_token: str | None
    default_metrics: tuple[str, ...]
    pymobiledevice3_python: str
    adb_path: str | None = None
    aapt2_path: str | None = None

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> "Settings":
        root = (base_dir or DEFAULT_BASE_DIR).resolve()

        default_env = root / ".env"
        if default_env.exists():
            load_dotenv(default_env, override=False, encoding="utf-8")
        data_dir = Path(os.getenv("CANARY_DATA_DIR", root / "data")).resolve()
        artifacts_dir = Path(os.getenv("CANARY_ARTIFACTS_DIR", root / "artifacts")).resolve()
        api_token = os.getenv("CANARY_API_TOKEN")
        if api_token is not None:
            api_token = api_token.strip() or None
        device_selector_mode = os.getenv("CANARY_DEVICE_SELECTOR", "auto").strip().lower()
        if device_selector_mode not in {"auto", "udid", "tunnel"}:
            device_selector_mode = "auto"

        settings = cls(
            app_name=os.getenv("CANARY_NAME", "Canary"),
            host=os.getenv("CANARY_HOST", "127.0.0.1"),
            port=int(os.getenv("CANARY_PORT", "8000")),
            base_dir=root,
            data_dir=data_dir,
            artifacts_dir=artifacts_dir,
            db_path=data_dir / "platform.sqlite3",
            reports_dir=artifacts_dir / "reports",
            mock_mode=_read_bool("CANARY_MOCK", False),
            device_selector_mode=device_selector_mode,
            prefer_tunnel_for_ios17=_read_bool("CANARY_PREFER_TUNNEL", True),
            auto_start_tunneld=_read_bool("CANARY_AUTO_START_TUNNELD", False),
            sysmon_interval_ms=int(os.getenv("CANARY_SYSMON_INTERVAL_MS", "1000")),
            pid_refresh_seconds=int(os.getenv("CANARY_PID_REFRESH_SECONDS", "5")),
            session_heartbeat_interval_sec=int(os.getenv("CANARY_SESSION_HEARTBEAT_INTERVAL_SEC", "15")),
            session_client_timeout_sec=int(os.getenv("CANARY_SESSION_CLIENT_TIMEOUT_SEC", "90")),
            session_client_check_sec=int(os.getenv("CANARY_SESSION_CLIENT_CHECK_SEC", "5")),
            api_token=api_token,
            default_metrics=("cpu", "memory", "fps", "network", "energy"),
            pymobiledevice3_python=os.getenv("CANARY_PYTHON", sys.executable),
            adb_path=os.getenv("CANARY_ADB_PATH") or None,
            aapt2_path=os.getenv("CANARY_AAPT2_PATH") or None,
        )
        settings.ensure_directories()
        return settings

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.artifacts_dir,
            self.reports_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
