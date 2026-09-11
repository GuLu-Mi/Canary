import pytest


def test_cpu_is_normalized_to_whole_device():
    from canary.collectors.android_proc import cpu_usage_percent, parse_total_cpu_ticks

    assert cpu_usage_percent(100, 800) == 12.5
    assert cpu_usage_percent(-1, 800) is None
    assert cpu_usage_percent(100, 0) is None
    assert cpu_usage_percent(900, 800) is None
    assert parse_total_cpu_ticks("cpu 1 2 3 4 5 6 7 8 999 999\ncpu0 99") == 36


def test_process_comm_parentheses_and_starttime():
    from canary.collectors.android_proc import parse_process_stat

    fields = ["S"] + ["0"] * 19
    fields[11:13] = ["30", "12"]
    fields[19] = "991"
    result = parse_process_stat("123 (a (b) c) " + " ".join(fields))
    assert (result.pid, result.process_ticks, result.starttime) == (123, 42, 991)


def test_memory_units_and_independent_categories():
    from canary.collectors.android_proc import (
        parse_rss_kib,
        parse_pss_kib,
        parse_memory_breakdown,
    )

    assert parse_rss_kib("VmRSS:\t153600 kB") == 153600
    assert parse_rss_kib("VmRSS: 5 MB") is None
    text = "App Summary\n Pss(KB) Rss(KB)\n Native Heap: 1024 4096\n TOTAL PSS: 2048 TOTAL RSS: 8192\n"
    assert parse_pss_kib(text) == 2048
    rows = parse_memory_breakdown(text)
    assert rows["native"] == {"pss_mib": 1.0, "rss_mib": 4.0}
    assert rows["java"]["pss_mib"] is None
