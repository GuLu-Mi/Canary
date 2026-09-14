import subprocess

import pytest


SECTIONS = (
    "boot_id",
    "process_stat_before",
    "process_status",
    "uptime_before",
    "total_stat_before",
    "process_stat_after",
    "total_stat_after",
    "uptime_after",
)


def process_stat(*, pid=12, ticks=110, starttime=99, name="app"):
    fields = ["S"] + ["0"] * 19
    fields[11] = str(ticks)
    fields[19] = str(starttime)
    return f"{pid} ({name}) " + " ".join(fields)


def snapshot_text(overrides=None):
    bodies = {
        "boot_id": (0, "boot-1"),
        "process_stat_before": (0, process_stat(ticks=109)),
        "process_status": (0, "Uid:\t10001\t10001\nVmRSS:\t153600 kB"),
        "uptime_before": (0, "0.09 0.00"),
        "total_stat_before": (0, "cpu 1070 0 0 0 0 0 0 0"),
        "process_stat_after": (0, process_stat(ticks=110)),
        "total_stat_after": (0, "cpu 1090 0 0 0 0 0 0 0"),
        "uptime_after": (0, "0.11 0.00"),
    }
    bodies.update(overrides or {})
    chunks = []
    for name in SECTIONS:
        rc, body = bodies[name]
        chunks.extend(
            (
                f"__CANARY_SECTION_BEGIN__ {name}\n",
                body,
                f"\n__CANARY_SECTION_RC__ {name} {rc}\n",
                f"__CANARY_SECTION_END__ {name}\n",
            )
        )
    return "".join(chunks)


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


def test_snapshot_parser_preserves_device_time_identity_and_midpoint_counters():
    from canary.collectors.android_proc import parse_process_snapshot

    snapshot = parse_process_snapshot(
        snapshot_text(
            {
                "process_stat_before": (0, process_stat(ticks=109, name="a (b) c")),
                "process_stat_after": (0, process_stat(ticks=110, name="a (b) c")),
            }
        )
    )

    assert snapshot.boot_id == "boot-1"
    assert snapshot.process_before.process_ticks == 109
    assert snapshot.process_after.process_ticks == 110
    assert snapshot.uid == 10001
    assert snapshot.rss_kib == 153600
    assert snapshot.uptime_before_ns == 90_000_000
    assert snapshot.uptime_after_ns == 110_000_000
    assert snapshot.total_before == 1070
    assert snapshot.total_after == 1090
    assert snapshot.total_twice == 2160
    assert snapshot.section_returncodes == dict.fromkeys(SECTIONS, 0)
    assert snapshot.section_errors == {}


def test_snapshot_parser_keeps_rss_when_cpu_section_is_denied():
    from canary.collectors.android_proc import parse_process_snapshot

    snapshot = parse_process_snapshot(
        snapshot_text({"total_stat_before": (1, "cat: /proc/stat: Permission denied")})
    )

    assert snapshot.total_before is None
    assert snapshot.rss_kib == 153600
    assert snapshot.section_returncodes["total_stat_before"] == 1
    assert snapshot.section_errors["total_stat_before"] == "cat: /proc/stat: Permission denied"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: text.rsplit("__CANARY_SECTION_END__ uptime_after", 1)[0],
        lambda text: text.replace(
            "__CANARY_SECTION_BEGIN__ boot_id\n",
            "__CANARY_SECTION_BEGIN__ boot_id\nboot-duplicate\n__CANARY_SECTION_RC__ boot_id 0\n"
            "__CANARY_SECTION_END__ boot_id\n__CANARY_SECTION_BEGIN__ boot_id\n",
            1,
        ),
        lambda text: text.replace(
            "__CANARY_SECTION_BEGIN__ process_status\nUid:\t10001\t10001\nVmRSS:\t153600 kB\n"
            "__CANARY_SECTION_RC__ process_status 0\n__CANARY_SECTION_END__ process_status\n",
            "",
        ),
    ],
    ids=("truncated", "duplicate", "missing"),
)
def test_snapshot_parser_rejects_ambiguous_section_framing(mutate):
    from canary.collectors.android_proc import parse_process_snapshot

    with pytest.raises(ValueError, match="snapshot protocol"):
        parse_process_snapshot(mutate(snapshot_text()))


def test_snapshot_command_rejects_invalid_pid():
    from canary.collectors.android_proc import build_process_snapshot_command

    for pid in (0, -1, True, "12", "12; id"):
        with pytest.raises(ValueError, match="positive integer"):
            build_process_snapshot_command(pid)


def test_generated_snapshot_shell_runs_all_sections_after_a_permission_failure():
    from canary.collectors.android_proc import (
        build_process_snapshot_command,
        parse_process_snapshot,
    )

    args = build_process_snapshot_command(12)
    fake_cat = r'''
cat() {
  case "$1" in
    /proc/sys/kernel/random/boot_id) printf 'boot-fixture\n' ;;
    /proc/12/stat)
      count=$((count + 1))
      if [ "$count" -eq 1 ]; then
        printf '12 (fixture (worker)) S 0 0 0 0 0 0 0 0 0 0 109 0 0 0 0 0 0 0 99\n'
      else
        printf '12 (fixture (worker)) S 0 0 0 0 0 0 0 0 0 0 110 0 0 0 0 0 0 0 99\n'
      fi ;;
    /proc/12/status) printf 'Uid:\t10001\t10001\nVmRSS:\t2048 kB\n' ;;
    /proc/uptime) printf '5.00 0.00\n' ;;
    /proc/stat) printf 'cat: /proc/stat: Permission denied\n'; return 1 ;;
    *) return 2 ;;
  esac
}
count=0
'''
    completed = subprocess.run(
        [args[0], args[1], fake_cat + args[2]],
        check=True,
        capture_output=True,
        text=True,
    )
    snapshot = parse_process_snapshot(completed.stdout)

    assert snapshot.boot_id == "boot-fixture"
    assert snapshot.process_after.process_ticks == 110
    assert snapshot.uid == 10001
    assert snapshot.rss_kib == 2048
    assert snapshot.total_before is None and snapshot.total_after is None
    assert snapshot.section_returncodes["total_stat_before"] == 1
    assert snapshot.section_returncodes["total_stat_after"] == 1
