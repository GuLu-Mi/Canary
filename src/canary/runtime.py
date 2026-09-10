from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .adapters.base import BaseMobileAdapter
from .adapters.mock import MockAdapter
from .adapters.pymobiledevice3_cli import Pymobiledevice3CliAdapter
from .db import Database
from .event_bus import EventBus
from .reporting import ReportRenderer
from .services import SessionManager
from .settings import Settings


@dataclass(slots=True)
class Runtime:
    settings: Settings
    db: Database
    event_bus: EventBus
    adapter: BaseMobileAdapter
    reports: ReportRenderer
    sessions: SessionManager


def build_runtime(settings: Settings) -> Runtime:
    db = Database(settings.db_path)
    event_bus = EventBus()
    adapter: BaseMobileAdapter = MockAdapter() if settings.mock_mode else Pymobiledevice3CliAdapter(settings)
    reports = ReportRenderer(Path(__file__).resolve().parent / "templates")
    sessions = SessionManager(settings=settings, db=db, adapter=adapter, event_bus=event_bus, reports=reports)
    return Runtime(
        settings=settings,
        db=db,
        event_bus=event_bus,
        adapter=adapter,
        reports=reports,
        sessions=sessions,
    )
