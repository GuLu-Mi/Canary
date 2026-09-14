from dataclasses import replace

import pytest


def counters(**changes):
    from canary.collectors.ios_cpu import parse_ios_cpu_counters

    return parse_ios_cpu_counters({
        "pid": 123, "uniqueID": 77, "cpuTotalUser": 1_000_000_000,
        "cpuTotalSystem": 0, "procAge": 10_000_000_000, **changes,
    })


@pytest.mark.parametrize("user,system,cores,expected", [
    (2_000_000_000, 0, 6, 16.666666666666668),
    (5_000_000_000, 2_000_000_000, 6, 100),
    (1_000_000_000, 0, 6, 0),
    (1_500_000_000, 500_000_000, 8, 12.5),
])
def test_cpu_uses_matching_device_interval_and_whole_device_time(user, system, cores, expected):
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    result = compute_ios_cpu_window(counters(), counters(
        cpuTotalUser=user, cpuTotalSystem=system, procAge=11_000_000_000,
    ), cores, 5_000_000_000)
    assert result.value == pytest.approx(expected)
    assert result.window_ns == 1_000_000_000


@pytest.mark.parametrize("changes,reason", [
    ({"identity": ("uniqueID", 88)}, "cpu_identity_changed"),
    ({"pid": 124}, "cpu_identity_changed"),
    ({"user_ns": 999_999_999}, "cpu_counter_reset"),
    ({"age_ns": 10_000_000_000}, "cpu_window_invalid"),
    ({"age_ns": 9_000_000_000}, "cpu_window_invalid"),
    ({"age_ns": 16_000_000_000}, "cpu_window_stale"),
    ({"user_ns": 8_000_000_000}, "cpu_value_invalid"),
])
def test_invalid_cpu_windows_are_rejected(changes, reason):
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    current = replace(counters(procAge=11_000_000_000), **changes)
    with pytest.raises(ValueError, match=reason):
        compute_ios_cpu_window(counters(), current, 6, 5_000_000_000)


def test_individual_system_counter_reset_cannot_hide_in_total_increase():
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    with pytest.raises(ValueError, match="cpu_counter_reset"):
        compute_ios_cpu_window(counters(cpuTotalSystem=100), counters(
            cpuTotalUser=2_000_000_000, procAge=11_000_000_000,
        ), 6, 5_000_000_000)


@pytest.mark.parametrize("cores", [0, -1, True, 6.5, None, "6"])
def test_unknown_or_invalid_core_count_cannot_produce_cpu(cores):
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    with pytest.raises(ValueError, match="cpu_core_count_invalid"):
        compute_ios_cpu_window(counters(), counters(procAge=11_000_000_000), cores, 5_000_000_000)


@pytest.mark.parametrize("key,value", [
    ("pid", 0), ("pid", True), ("cpuTotalUser", -1), ("cpuTotalSystem", float("nan")),
    ("procAge", float("inf")), ("procAge", "100"), ("uniqueID", None),
])
def test_cpu_parser_rejects_incomplete_identity_or_invalid_counters(key, value):
    with pytest.raises(ValueError):
        counters(**{key: value})


def test_cpu_parser_requires_age_and_can_use_start_time_identity():
    from canary.collectors.ios_cpu import parse_ios_cpu_counters

    payload = dict(pid=123, startAbsTime=77, cpuTotalUser=10, cpuTotalSystem=20, procAge=100)
    assert parse_ios_cpu_counters(payload).identity == ("startAbsTime", 77)
    del payload["procAge"]
    with pytest.raises(ValueError, match="cpu_fields_missing"):
        parse_ios_cpu_counters(payload)


@pytest.mark.parametrize("field,value", [
    ("user_ns", float("nan")), ("system_ns", float("inf")), ("age_ns", float("nan")),
    ("age_ns", True), ("user_ns", 1.5), ("pid", 0),
])
def test_calculator_rejects_invalid_direct_counter_objects(field, value):
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    with pytest.raises(ValueError, match="cpu_value_invalid"):
        compute_ios_cpu_window(counters(), replace(counters(procAge=11_000_000_000), **{field: value}), 6, 5_000_000_000)


@pytest.mark.parametrize("limit", [float("nan"), float("inf"), True, 0, -1])
def test_calculator_requires_valid_stale_window_limit(limit):
    from canary.collectors.ios_cpu import compute_ios_cpu_window

    with pytest.raises(ValueError, match="cpu_window_invalid"):
        compute_ios_cpu_window(counters(), counters(procAge=11_000_000_000), 6, limit)


def test_zero_unique_id_uses_positive_start_identity_or_rejects():
    assert counters(uniqueID=0, startAbsTime=99).identity == ("startAbsTime", 99)
    with pytest.raises(ValueError, match="cpu_fields_missing"):
        counters(uniqueID=0)
