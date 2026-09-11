from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone


class CollectionClock:
    def __init__(self, start_utc: datetime | None = None, start_monotonic_ns: int | None = None):
        self.start_utc = start_utc or datetime.now(timezone.utc)
        self.start_monotonic_ns = time.monotonic_ns() if start_monotonic_ns is None else start_monotonic_ns

    def stamp(self, monotonic_ns: int | None = None, window_ns: int = 0) -> tuple[str, float, float]:
        current = time.monotonic_ns() if monotonic_ns is None else monotonic_ns
        elapsed = max(0, current - self.start_monotonic_ns) / 1_000_000_000
        return (self.start_utc + timedelta(seconds=elapsed)).isoformat(), elapsed, max(0, window_ns) / 1_000_000_000

    def elapsed_sec(self) -> float:
        return self.stamp()[1]
