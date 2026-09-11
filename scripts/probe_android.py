#!/usr/bin/env python3
"""Bounded read-only Android diagnostics. No app launches or device mutations."""
from __future__ import annotations
import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time
from canary.adapters.adb import (
    AdbClient,
    AdbTimeoutError,
    AdbOutputLimitError,
    validate_package,
)
from canary.collectors.android_network import NETWORK_COMMANDS, parse_uid_totals
from canary.collectors.android_proc import parse_process_stat, parse_total_cpu_ticks, parse_rss_kib, parse_pss_kib
from canary.metric_catalog import device_id_for

FORMAT_VERSION = 2


def allowed_command(args: list[str]) -> None:
    fixed = [
        ["am", "get-current-user"],
        ["cat", "/proc/stat"],
        ["cat", "/proc/uptime"],
        ["ps", "-A", "-o", "PID,UID,NAME"],
        ["perfetto", "--query"],
    ] + list(NETWORK_COMMANDS.values())
    if args in fixed:
        return
    if (
        len(args) == 2
        and args[0] == "getprop"
        and args[1]
        in (
            "ro.product.model",
            "ro.build.version.sdk",
            "ro.build.version.release",
            "ro.build.fingerprint",
        )
    ):
        return
    if len(args) == 2 and args[0] == "cat" and re.fullmatch(r"/proc/\d+/(?:stat|status|cmdline)", args[1]):
        return
    if len(args) == 5 and args[:4] == ["dumpsys", "meminfo", "--local", "-s"] and args[4].isdigit():
        return
    if (
        len(args) == 8
        and args[:4] == ["pm", "list", "packages", "--user"]
        and args[4].isdigit()
        and args[5:7] == ["-U", "--show-versioncode"]
    ):
        validate_package(args[7])
        return
    raise ValueError("Command is not in the read-only diagnostic allowlist")


async def probe(serial: str, package: str, seconds: float, *, adb=None):
    validate_package(package)
    if not serial or seconds <= 0 or seconds > 1800:
        raise ValueError("Serial and duration (0, 1800] required")
    adb = adb or AdbClient()
    deadline = time.monotonic() + seconds
    result = {
        "environment": {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "device_id": device_id_for("android", serial),
            "package": package,
            "format_version": FORMAT_VERSION,
        },
        "probes": [],
        "command_timings": [],
        "support_decisions": {},
    }

    async def run(name, args, parser=None):
        allowed_command(args)
        started = time.monotonic()
        record = {
            "name": name,
            "command": args,
            "format_version": FORMAT_VERSION,
            "command_success": False,
            "valid_target_records": False,
            "continuing_new_records": False,
        }
        try:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AdbTimeoutError("Diagnostic time budget exhausted")
            completed = await adb.shell(serial, args, timeout_sec=min(4, remaining), max_bytes=2_000_000)
            text = completed.stdout + "\n" + completed.stderr
            status = "success"
            if any(x in text.lower() for x in ("permission denied", "not permitted", "unauthorized")):
                status = "denied"
            elif completed.returncode or any(
                x in text.lower()
                for x in (
                    "can't find service",
                    "not found",
                    "unknown command",
                    "device offline",
                )
            ):
                status = "unsupported"
            record.update(
                status=status,
                returncode=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
                command_success=status == "success",
            )
            parsed = parser(completed.stdout) if parser and status == "success" else None
            if parser and status == "success":
                record["valid_target_records"] = bool(parsed)
                if not parsed:
                    record["status"] = "no_target"
            record["duration_sec"] = completed.duration_sec
        except AdbTimeoutError:
            record.update(status="timeout", returncode=None)
            parsed = None
        except (FileNotFoundError, AdbOutputLimitError, ValueError) as exc:
            record.update(status="unsupported", returncode=None, error=str(exc))
            parsed = None
        record.setdefault("duration_sec", time.monotonic() - started)
        result["probes"].append(record)
        result["command_timings"].append({"name": name, "duration_sec": record["duration_sec"]})
        return record, parsed

    for prop in (
        "ro.product.model",
        "ro.build.version.sdk",
        "ro.build.version.release",
        "ro.build.fingerprint",
    ):
        rec, _ = await run(prop, ["getprop", prop])
        result["environment"][prop] = rec.get("stdout", "").strip()
    current, _ = await run("current_user", ["am", "get-current-user"])
    user_text = current.get("stdout", "").strip()
    user = int(user_text) if user_text.isdigit() else None
    uid = None
    if user is not None:
        rec, _ = await run(
            "package",
            [
                "pm",
                "list",
                "packages",
                "--user",
                str(user),
                "-U",
                "--show-versioncode",
                package,
            ],
        )
        match = re.search(
            r"package:" + re.escape(package) + r"\b[^\n]*uid:(\d+)",
            rec.get("stdout", ""),
        )
        uid = int(match[1]) if match else None
    ps, _ = await run("processes", ["ps", "-A", "-o", "PID,UID,NAME"])
    for line in ps.get("stdout", "").splitlines():
        fields = line.split(None, 2)
        if (
            len(fields) == 3
            and fields[0].isdigit()
            and fields[1].isdigit()
            and int(fields[1]) == uid
            and (fields[2] == package or fields[2].startswith(package + ":"))
        ):
            for field in ("stat", "status", "cmdline"):
                await run(
                    "process_" + field,
                    ["cat", f"/proc/{fields[0]}/{field}"],
                    {"stat": parse_process_stat, "status": parse_rss_kib, "cmdline": lambda text: text.split("\0")[0] == fields[2]}[field],
                )
            await run("meminfo", ["dumpsys", "meminfo", "--local", "-s", fields[0]], parse_pss_kib)
    await run("cpu", ["cat", "/proc/stat"], parse_total_cpu_ticks)
    api_text = result["environment"].get("ro.build.version.sdk", "")
    api_level = int(api_text) if api_text.isdigit() else None
    if api_level is not None and api_level >= 31:
        await run(
            "android_screen_fps", ["perfetto", "--query"],
            lambda text: "android.surfaceflinger.frametimeline" in text,
        )
    else:
        result["probes"].append({
            "name": "android_screen_fps", "format_version": FORMAT_VERSION,
            "status": "unsupported" if api_level is not None else "no_target",
            "command_success": False, "valid_target_records": False, "continuing_new_records": False,
            "reason": "屏幕帧率需要 Android 12（API 31）或更新版本" if api_level is not None else "无法读取 Android API 版本",
        })
    for source, command in NETWORK_COMMANDS.items():
        await run(
            source,
            command,
            lambda text: parse_uid_totals(text, uid) if uid is not None else None,
        )
    for name in {p["name"] for p in result["probes"]}:
        records = [p for p in result["probes"] if p["name"] == name]
        result["support_decisions"][name] = {
            "command_success": any(p["command_success"] for p in records),
            "valid_target_records": any(p["valid_target_records"] for p in records),
            "continuing_new_records": any(p["continuing_new_records"] for p in records),
        }
    return sanitize_result(result, package)


def sanitize_result(result, package):
    """Persist target evidence only; broad system dumps never leave memory."""
    environment = result["environment"]
    serial = environment.pop("serial", None)
    if serial:
        environment["device_id"] = device_id_for("android", serial)
    environment.pop("ro.build.fingerprint", None)
    for record in result["probes"]:
        name = record["name"]
        raw = record.pop("stdout", "")
        record.pop("stderr", None)
        if name in NETWORK_COMMANDS:
            record["raw_output_omitted"] = "System-wide UID counters; support decision retained"
        elif name == "processes":
            record["stdout"] = "\n".join(line for line in raw.splitlines() if package in line)
        elif name == "android_screen_fps":
            record["stdout"] = "\n".join(line for line in raw.splitlines() if "android.surfaceflinger.frametimeline" in line)
        elif name == "ro.build.fingerprint":
            record["raw_output_omitted"] = "Device fingerprint"
        else:
            record["stdout"] = raw
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--seconds", type=float, default=15, help="Overall diagnostic command time budget (default: 15 seconds)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = asyncio.run(probe(args.serial, args.package, args.seconds))
    except ValueError as exc:
        parser.error(str(exc))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
