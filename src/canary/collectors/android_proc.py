"""Strict parsers for per-process Android counters; all memory input is KiB."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class ProcessCounters:
    pid: int
    starttime: int
    process_ticks: int


def parse_process_stat(text: str) -> ProcessCounters:
    end = text.rfind(")")
    if end < 0:
        raise ValueError("Invalid process stat")
    fields = text[end + 1 :].split()
    return ProcessCounters(int(text.split("(", 1)[0]), int(fields[19]), int(fields[11]) + int(fields[12]))


def parse_total_cpu_ticks(text: str) -> int:
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu" and len(fields) >= 9:
            return sum(int(x) for x in fields[1:9])
    raise ValueError("Missing aggregate CPU counters")


def cpu_usage_percent(process_delta: int, system_delta: int) -> float | None:
    if system_delta <= 0 or process_delta < 0 or process_delta > system_delta:
        return None
    return process_delta / system_delta * 100


def parse_rss_kib(text: str) -> int | None:
    m = re.search(r"^VmRSS:\s*(\d+)\s+kB\s*$", text, re.M)
    return int(m[1]) if m else None


def parse_pss_kib(text: str) -> int | None:
    m = re.search(r"\bTOTAL PSS:\s*(\d+)", text)
    if not m:
        m = re.search(r"^\s*TOTAL\s+(\d+)\s", text, re.M)
    return int(m[1]) if m else None


def parse_memory_breakdown(text: str) -> dict[str, dict[str, float | None]]:
    labels = {
        "java": "Java Heap",
        "native": "Native Heap",
        "graphics": "Graphics",
        "code": "Code",
        "stack": "Stack",
        "private_other": "Private Other",
        "system": "System",
    }
    summary = text.split("App Summary", 1)[-1]
    dual = bool(re.search(r"Pss\(KB\)\s+Rss\(KB\)", summary, re.I))
    result = {}
    for key, label in labels.items():
        match = re.search(r"^\s*" + re.escape(label) + r":\s*(\d+)(?:\s+(\d+))?\s*$", summary, re.M)
        result[key] = {
            "pss_mib": int(match[1]) / 1024 if match else None,
            "rss_mib": int(match[2]) / 1024 if match and dual and match[2] else None,
        }
    return result
