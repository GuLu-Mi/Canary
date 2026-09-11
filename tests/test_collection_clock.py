from datetime import datetime, timezone


def test_elapsed_and_timestamp_use_same_monotonic_anchor():
    from canary.collectors.clock import CollectionClock

    clock = CollectionClock(datetime(2026, 9, 11, tzinfo=timezone.utc), 1_000_000_000)
    ts, elapsed, window = clock.stamp(3_500_000_000, 500_000_000)
    assert ts == "2026-09-11T00:00:02.500000+00:00"
    assert elapsed == 2.5
    assert window == 0.5
