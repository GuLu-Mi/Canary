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
