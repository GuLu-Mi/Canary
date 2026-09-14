"""CPU time deltas measured over the same device process-age interval (ns)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class IOSCpuCounters:
    pid: int
    identity: tuple[str, int]
    user_ns: int
    system_ns: int
    age_ns: int

@dataclass(frozen=True)
class IOSCpuWindow:
    value: float
    window_ns: int

def process_identity(payload: dict) -> tuple[str, int]:
    identity = next(
        ((key, payload[key]) for key in ("uniqueID", "startAbsTime")
         if type(payload.get(key)) is int and payload[key] > 0),
        None,
    )
    if identity is None:
        raise ValueError("cpu_fields_missing")
    return identity


def parse_ios_cpu_counters(payload: dict) -> IOSCpuCounters:
    keys = ("pid", "cpuTotalUser", "cpuTotalSystem", "procAge")
    if any(key not in payload for key in keys):
        raise ValueError("cpu_fields_missing")
    if any(type(payload[key]) is not int or payload[key] < 0 for key in keys):
        raise ValueError("cpu_value_invalid")
    if payload["pid"] == 0:
        raise ValueError("cpu_value_invalid")
    identity = process_identity(payload)
    return IOSCpuCounters(payload["pid"], identity, payload["cpuTotalUser"],
                          payload["cpuTotalSystem"], payload["procAge"])


def compute_ios_cpu_window(previous: IOSCpuCounters, current: IOSCpuCounters,
                           core_count: int, max_window_ns: int) -> IOSCpuWindow:
    if type(core_count) is not int or core_count <= 0:
        raise ValueError("cpu_core_count_invalid")
    if type(max_window_ns) is not int or max_window_ns <= 0:
        raise ValueError("cpu_window_invalid")
    for item in (previous, current):
        if (type(item.pid) is not int or item.pid <= 0
                or any(type(value) is not int or value < 0 for value in (item.user_ns, item.system_ns, item.age_ns))):
            raise ValueError("cpu_value_invalid")
    if (previous.pid, previous.identity) != (current.pid, current.identity):
        raise ValueError("cpu_identity_changed")
    if current.user_ns < previous.user_ns or current.system_ns < previous.system_ns:
        raise ValueError("cpu_counter_reset")
    window_ns = current.age_ns - previous.age_ns
    if window_ns <= 0:
        raise ValueError("cpu_window_invalid")
    if window_ns > max_window_ns:
        raise ValueError("cpu_window_stale")
    cpu_delta = current.user_ns - previous.user_ns + current.system_ns - previous.system_ns
    if cpu_delta > window_ns * core_count:
        raise ValueError("cpu_value_invalid")
    return IOSCpuWindow(100.0 * cpu_delta / (window_ns * core_count), window_ns)
