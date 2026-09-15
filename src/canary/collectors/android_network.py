"""Current application UID counters only; historical buckets are not rates."""

import math
import re

NETWORK_COMMANDS = {
    "android.netstats.uid": ["dumpsys", "netstats"],
    "android.connectivity.uid": ["dumpsys", "connectivity", "trafficcontroller"],
    "android.netd.uid": ["dumpsys", "netd", "trafficcontroller"],
}


def parse_uid_totals(text: str, uid: int) -> tuple[int, int] | None:
    active = False
    header = None
    found = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("mAppUidStatsMap:"):
            active = stripped == "mAppUidStatsMap:"
            header = None
            continue
        if not active:
            continue
        columns = stripped.split()
        if not columns:
            continue
        if columns[0] == "uid":
            if set(columns) == {"uid", "rxBytes", "rxPackets", "txBytes", "txPackets"} and len(columns) == 5:
                header = columns
            else:
                active = False
            continue
        if header and re.fullmatch(r"[+-]?[0-9]+", columns[0]):
            # Some Android builds include signed special UIDs. Only that column
            # is signed; byte/packet counters must remain nonnegative integers.
            if len(columns) != len(header) or not all(re.fullmatch(r"[0-9]+", v) for v in columns[1:]):
                return None
            row = dict(zip(header, map(int, columns)))
            if row["uid"] == uid:
                found.append((row["rxBytes"], row["txBytes"]))
        else:
            active = False
    return found[0] if len(found) == 1 else None


def uid_rate_kibps(previous: tuple[int, int], current: tuple[int, int], elapsed_sec: float) -> tuple[float, float] | None:
    delta = (current[0] - previous[0], current[1] - previous[1])
    if not math.isfinite(elapsed_sec) or elapsed_sec <= 0 or min(delta) < 0:
        return None
    return delta[0] / 1024 / elapsed_sec, delta[1] / 1024 / elapsed_sec
