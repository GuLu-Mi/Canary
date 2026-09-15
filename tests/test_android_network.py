import pytest


def test_uid_rates_real_time():
    from canary.collectors.android_network import uid_rate_kibps

    assert uid_rate_kibps((0, 0), (102400, 51200), 2) == (50, 25)
    assert uid_rate_kibps((1, 0), (0, 0), 2) is None
    assert uid_rate_kibps((0, 0), (0, 0), 2) == (0, 0)


def test_uid_map_requires_named_table_unique_uid():
    from canary.collectors.android_network import parse_uid_totals

    text = "mAppUidStatsMap: OK\nmStatsMapA: OK\nmAppUidStatsMap:\n uid rxBytes rxPackets txBytes txPackets\n 10537 487815336 240700 16554882 116788\n"
    assert parse_uid_totals(text, 10537) == (487815336, 16554882)
    assert parse_uid_totals("mAppUidStatsMap: OK", 10537) is None
    assert parse_uid_totals(text + " 10537 10 1 10 1\n", 10537) is None
    assert parse_uid_totals(text.replace("mAppUidStatsMap:", "mStatsMapA:"), 10537) is None


@pytest.mark.parametrize("special_uid", ["-253", "+253"])
def test_signed_uid_row_does_not_hide_later_application_counters(special_uid):
    from canary.collectors.android_network import parse_uid_totals

    text = (
        "mAppUidStatsMap: OK\nmAppUidStatsMap:\n"
        " uid rxBytes rxPackets txBytes txPackets\n"
        f" {special_uid} 421832 1650 2326162 2595\n"
        " 10399 80913822 65043 4309325 32108\n"
        "mStatsMapA:\n 10399 999999 1 999999 1\n"
    )
    assert parse_uid_totals(text, 10399) == (80913822, 4309325)
    assert parse_uid_totals(text, 10001) is None


@pytest.mark.parametrize("duplicate", ["10399 10 1 20 1", "10399 -10 1 20 1", "10399 bad 1 20 1"])
def test_signed_uid_does_not_hide_duplicate_or_invalid_target_row(duplicate):
    from canary.collectors.android_network import parse_uid_totals

    text = (
        "mAppUidStatsMap:\n uid rxBytes rxPackets txBytes txPackets\n"
        " 10399 100 1 200 1\n -253 0 0 0 0\n"
        f" {duplicate}\n"
    )
    assert parse_uid_totals(text, 10399) is None


@pytest.mark.parametrize("row", ["10399 -1 1 2 1", "10399 1 -1 2 1", "10399 1 1 -2 1", "10399 1 1 2 -1"])
def test_network_counters_remain_unsigned(row):
    from canary.collectors.android_network import parse_uid_totals

    assert parse_uid_totals("mAppUidStatsMap:\nuid rxBytes rxPackets txBytes txPackets\n" + row, 10399) is None
