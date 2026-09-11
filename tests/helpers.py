from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Generator

from fastapi.testclient import TestClient

from canary.app import create_app
from canary.db import Database
from canary.metric_catalog import ios_definitions
from canary.schemas import AppInfo, CapturePlan, CaptureRequest, CollectionSample, DeviceInfo, ProcessTarget
from canary.settings import Settings


def wait_for_condition(
    check_fn: Callable[[], bool],
    *,
    timeout: float = 10.0,
    interval: float = 0.2,
    message: str = "Condition not met within timeout",
) -> None:
    """Poll *check_fn* until it returns True, or raise AssertionError after *timeout* seconds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check_fn():
            return
        time.sleep(interval)
    raise AssertionError(message)

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "src" / "canary" / "templates"


@contextmanager
def env_vars(**kwargs: str) -> Generator[None, None, None]:
    """Temporarily set environment variables and restore them on exit."""
    old_values = {}
    for key, value in kwargs.items():
        old_values[key] = os.environ.get(key)
        os.environ[key] = value
    try:
        yield
    finally:
        for key in kwargs:
            if old_values[key] is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old_values[key]


def make_test_settings(temp_dir: Path) -> Settings:
    """Create a Settings instance with mock mode enabled and temp directory."""
    with env_vars(CANARY_MOCK="1"):
        return Settings.from_env(temp_dir)


def make_test_client(temp_dir: Path) -> tuple[TestClient, Settings]:
    """Create a TestClient with mock settings."""
    settings = make_test_settings(temp_dir)
    app = create_app(settings)
    return TestClient(app), settings


def make_capture_plan(request: CaptureRequest) -> CapturePlan:
    return CapturePlan(
        device=DeviceInfo(device_id=request.device_id, name="Test iPhone"),
        app=AppInfo(app_id=request.app_id, name=request.app_id, user_id=request.user_id),
        target=ProcessTarget(pid=4242, process_name=request.app_id),
        definitions=ios_definitions(request.groups),
    )


def create_test_session(db: Database, request: CaptureRequest, **kwargs):
    return db.create_session(request, plan=make_capture_plan(request), **kwargs)


def add_sample(
    db: Database, session_id: str, metric_id: str, value: float, *,
    elapsed_sec: float = 1, window_sec: float = 1,
    ts: str = "2026-09-10T00:00:01+00:00", metadata=None,
):
    db.add_collection_event(
        session_id,
        CollectionSample(
            metric_id=metric_id, value=value, ts=ts, elapsed_sec=elapsed_sec,
            window_sec=window_sec, metadata=metadata or {},
        ),
    )
