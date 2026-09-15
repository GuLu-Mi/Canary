"""Strict parsers for per-process Android counters; all memory input is KiB."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re


@dataclass(frozen=True)
class ProcessCounters:
    pid: int
    starttime: int
    process_ticks: int


SNAPSHOT_SECTIONS = (
    "boot_id",
    "process_stat_before",
    "process_status",
    "uptime_before",
    "total_stat_before",
    "process_stat_after",
    "total_stat_after",
    "uptime_after",
)


@dataclass(frozen=True)
class AndroidProcessSnapshot:
    boot_id: str | None
    process_before: ProcessCounters | None
    process_after: ProcessCounters | None
    uid: int | None
    rss_kib: int | None
    uptime_before_ns: int | None
    uptime_after_ns: int | None
    total_before: int | None
    total_after: int | None
    section_returncodes: dict[str, int]
    section_errors: dict[str, str]

    @property
    def uptime_midpoint_ns(self) -> int | None:
        if self.uptime_before_ns is None or self.uptime_after_ns is None:
            return None
        return (self.uptime_before_ns + self.uptime_after_ns) // 2

    @property
    def snapshot_span_ns(self) -> int | None:
        if self.uptime_before_ns is None or self.uptime_after_ns is None:
            return None
        return self.uptime_after_ns - self.uptime_before_ns

    @property
    def total_twice(self) -> int | None:
        if self.total_before is None or self.total_after is None:
            return None
        return self.total_before + self.total_after

    @property
    def total_span(self) -> int | None:
        if self.total_before is None or self.total_after is None:
            return None
        return self.total_after - self.total_before


def build_process_snapshot_command(pid: int) -> list[str]:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        raise ValueError("PID must be a positive integer")
    paths = {
        "boot_id": "/proc/sys/kernel/random/boot_id",
        "process_stat_before": f"/proc/{pid}/stat",
        "process_status": f"/proc/{pid}/status",
        "uptime_before": "/proc/uptime",
        "total_stat_before": "/proc/stat",
        "process_stat_after": f"/proc/{pid}/stat",
        "total_stat_after": "/proc/stat",
        "uptime_after": "/proc/uptime",
    }
    blocks = []
    for name in SNAPSHOT_SECTIONS[:3]:
        blocks.append(
            f"echo '__CANARY_SECTION_BEGIN__ {name}'\n"
            f"cat {paths[name]} 2>&1\n"
            "canary_rc=$?\n"
            f"echo; echo \"__CANARY_SECTION_RC__ {name} $canary_rc\"\n"
            f"echo '__CANARY_SECTION_END__ {name}'"
        )

    # Android may implement printf and cat as external commands. Keep forks and
    # output outside the uptime bracket; only shell builtins read CPU counters.
    for name in SNAPSHOT_SECTIONS[3:]:
        if name == "process_stat_after":
            # comm can contain newlines and backslashes, so retain the whole stat.
            blocks.append(
                f"canary_{name}=''; canary_rc_{name}=1\n"
                "{\n"
                "  while IFS= read -r canary_line || [ -n \"$canary_line\" ]; do\n"
                f'    canary_{name}="${{canary_{name}}}${{canary_line}}\n"\n'
                f"    canary_rc_{name}=0\n"
                "  done\n"
                f"}} 2>/dev/null < {paths[name]} || canary_rc_{name}=$?"
            )
        else:
            # Only the aggregate first line of /proc/stat is needed.
            blocks.append(
                f"canary_{name}=''\n"
                f"IFS= read -r canary_{name} 2>/dev/null < {paths[name]}\n"
                f"canary_rc_{name}=$?"
            )

    for name in SNAPSHOT_SECTIONS[3:]:
        blocks.append(
            f"echo '__CANARY_SECTION_BEGIN__ {name}'\n"
            f'if [ "$canary_rc_{name}" -eq 0 ]; then\n'
            f'  printf \'%s\\n\' "$canary_{name}"\n'
            "else\n"
            f"  echo 'Unable to read {name} during CPU snapshot'\n"
            # A later read may recover an error message, never a valid sample.
            f"  cat {paths[name]} 2>&1\n"
            "fi\n"
            f'echo; echo "__CANARY_SECTION_RC__ {name} $canary_rc_{name}"\n'
            f"echo '__CANARY_SECTION_END__ {name}'"
        )
    return ["sh", "-c", "\n".join(blocks)]


def _parse_snapshot_sections(stdout: str) -> tuple[dict[str, str], dict[str, int]]:
    lines = stdout.splitlines()
    bodies: dict[str, str] = {}
    returncodes: dict[str, int] = {}
    index = 0
    for name in SNAPSHOT_SECTIONS:
        begin = f"__CANARY_SECTION_BEGIN__ {name}"
        if index >= len(lines) or lines[index] != begin:
            raise ValueError(f"Invalid process snapshot protocol: missing {begin}")
        index += 1
        body = []
        rc_prefix = f"__CANARY_SECTION_RC__ {name} "
        while index < len(lines) and not lines[index].startswith(rc_prefix):
            body.append(lines[index])
            index += 1
        if index >= len(lines):
            raise ValueError(f"Invalid process snapshot protocol: missing return code for {name}")
        rc_text = lines[index][len(rc_prefix) :]
        if not re.fullmatch(r"\d+", rc_text):
            raise ValueError(f"Invalid process snapshot protocol: invalid return code for {name}")
        index += 1
        end = f"__CANARY_SECTION_END__ {name}"
        if index >= len(lines) or lines[index] != end:
            raise ValueError(f"Invalid process snapshot protocol: missing {end}")
        index += 1
        bodies[name] = "\n".join(body).strip()
        returncodes[name] = int(rc_text)
    if any(line.strip() for line in lines[index:]):
        raise ValueError("Invalid process snapshot protocol: trailing output")
    return bodies, returncodes


def _uptime_ns(text: str) -> int:
    try:
        value = Decimal(text.split()[0])
    except (IndexError, InvalidOperation) as exc:
        raise ValueError("Invalid device uptime") from exc
    if not value.is_finite() or value < 0:
        raise ValueError("Invalid device uptime")
    return int(value * 1_000_000_000)


def parse_process_snapshot(stdout: str) -> AndroidProcessSnapshot:
    bodies, returncodes = _parse_snapshot_sections(stdout)
    errors = {
        name: bodies[name]
        for name, returncode in returncodes.items()
        if returncode != 0
    }

    def parsed(name, parser):
        if returncodes[name] != 0:
            return None
        try:
            return parser(bodies[name])
        except (ValueError, IndexError) as exc:
            errors[name] = str(exc)
            return None

    status = bodies["process_status"] if returncodes["process_status"] == 0 else ""
    uid_match = re.search(r"^Uid:\s*(\d+)", status, re.M)
    boot_id = bodies["boot_id"].strip() if returncodes["boot_id"] == 0 else ""
    if not boot_id and returncodes["boot_id"] == 0:
        errors["boot_id"] = "Missing device boot identity"
    return AndroidProcessSnapshot(
        boot_id=boot_id or None,
        process_before=parsed("process_stat_before", parse_process_stat),
        process_after=parsed("process_stat_after", parse_process_stat),
        uid=int(uid_match[1]) if uid_match else None,
        rss_kib=parse_rss_kib(status),
        uptime_before_ns=parsed("uptime_before", _uptime_ns),
        uptime_after_ns=parsed("uptime_after", _uptime_ns),
        total_before=parsed("total_stat_before", parse_total_cpu_ticks),
        total_after=parsed("total_stat_after", parse_total_cpu_ticks),
        section_returncodes=returncodes,
        section_errors=errors,
    )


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
