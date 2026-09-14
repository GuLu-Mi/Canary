from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import time
from pathlib import Path
from typing import Any

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.lockdown_service_provider import LockdownServiceProvider
from pymobiledevice3.services.dvt.instruments.dvt_provider import DvtProvider
from pymobiledevice3.services.dvt.instruments.graphics import Graphics
from pymobiledevice3.services.dvt.instruments.sysmontap import Sysmontap
from pymobiledevice3.services.pcapd import PcapdService
from pymobiledevice3.tunneld.api import TUNNELD_DEFAULT_ADDRESS, get_tunneld_devices

from .utils import utc_now_iso
from .collectors.ios_cpu import process_identity


FPS_EXACT_KEYS = {
    "fps",
    "appfps",
    "coreanimationfps",
    "framespersecond",
    "coreanimationframespersecond",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Stream iOS app runtime metrics as JSONL")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(subparser: argparse.ArgumentParser) -> None:
        subparser.add_argument("--selector", choices=("udid", "tunnel"), required=True)
        subparser.add_argument("--device", required=True)
        subparser.add_argument("--pid", type=int, required=True)
        subparser.add_argument("--output", type=Path, required=True)

    add_common(subparsers.add_parser("network", help="Stream app network throughput"))
    add_common(subparsers.add_parser("graphics", help="Stream device graphics FPS"))
    sysmon = subparsers.add_parser("sysmon", help="Stream process CPU counters and memory")
    add_common(sysmon)
    sysmon.add_argument("--interval", type=int, default=1000)

    return parser.parse_args()


async def resolve_service_provider(selector: str, device: str) -> LockdownServiceProvider:
    if selector == "udid":
        return await create_using_usbmux(serial=device)

    udid = device.strip()
    port = TUNNELD_DEFAULT_ADDRESS[1]
    if ":" in udid:
        udid, raw_port = udid.split(":", 1)
        port = int(raw_port)

    service_providers = await get_tunneld_devices((TUNNELD_DEFAULT_ADDRESS[0], port))
    if not service_providers:
        raise RuntimeError("No tunneld devices are currently available")

    chosen = next((provider for provider in service_providers if provider.udid == udid), None)
    if chosen is None:
        for provider in service_providers:
            await provider.close()
        raise RuntimeError(f"Unable to locate tunnel device {udid}")

    for provider in service_providers:
        if provider is chosen:
            continue
        await provider.close()

    return chosen


async def resolve_network_provider(selector: str, device: str) -> LockdownServiceProvider:
    # pcapd preserves PID attribution for app traffic and is accessible over usbmux.
    # Fall back to the original selector only if usbmux cannot open the device.
    serial = device.split(":", 1)[0].strip()
    try:
        return await create_using_usbmux(serial=serial)
    except Exception:
        return await resolve_service_provider(selector, device)


def write_json_line(output_path: Path, payload: dict[str, Any]) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")


def _normalize_key(key: str) -> str:
    return key.replace("_", "").replace("-", "").replace(" ", "").lower()


def extract_fps_value(payload: Any) -> tuple[float | None, str | None]:
    keyed_candidates: list[tuple[int, int, float, str]] = []
    numeric_candidates: list[tuple[int, float, str]] = []

    def walk(value: Any, path: list[str]) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            numeric_value = float(value)
            if not 0 <= numeric_value <= 240:
                return
            path_str = ".".join(path) if path else "value"
            numeric_candidates.append((len(path), numeric_value, path_str))
            if path:
                normalized = _normalize_key(path[-1])
                score = 0
                if normalized in FPS_EXACT_KEYS:
                    score = 100
                elif "fps" in normalized:
                    score = 80
                elif "frame" in normalized and "second" in normalized:
                    score = 70
                elif normalized.endswith("rate"):
                    score = 20
                if score:
                    keyed_candidates.append((score, len(path), numeric_value, path_str))
            return
        if isinstance(value, dict):
            for key, nested in value.items():
                walk(nested, [*path, str(key)])
            return
        if isinstance(value, (list, tuple)):
            for index, nested in enumerate(value):
                walk(nested, [*path, str(index)])

    walk(payload, [])

    if keyed_candidates:
        score, depth, numeric_value, path_str = sorted(keyed_candidates, key=lambda item: (-item[0], item[1]))[0]
        return numeric_value, path_str

    if len(numeric_candidates) == 1:
        _, numeric_value, path_str = numeric_candidates[0]
        return numeric_value, path_str

    small_candidates = [item for item in numeric_candidates if 1 <= item[1] <= 120]
    if len(small_candidates) == 1:
        _, numeric_value, path_str = small_candidates[0]
        return numeric_value, path_str

    return None, None


async def stream_network_metrics(
    selector: str,
    device: str,
    pid: int,
    output_path: Path,
    *,
    interval_sec: float = 1.0,
) -> None:
    service_provider = await resolve_network_provider(selector, device)
    try:
        async with PcapdService(service_provider) as pcapd:
            await stream_network_packet_samples(
                pcapd.watch(process=str(pid)),
                pid,
                output_path,
                interval_sec=interval_sec,
            )
    finally:
        close = getattr(service_provider, "close", None)
        if callable(close):
            with contextlib.suppress(Exception):
                await close()


async def stream_network_packet_samples(
    packet_stream: Any,
    pid: int,
    output_path: Path,
    *,
    interval_sec: float = 1.0,
) -> None:
    packet_iter = aiter(packet_stream)
    loop = asyncio.get_running_loop()
    window_started_at = loop.time()
    window_bytes = 0
    window_packets = 0
    pending_packet: asyncio.Task[Any] | None = None

    def emit_sample(elapsed: float) -> None:
        speed_kbps = round(window_bytes / max(elapsed, 1e-6) / 1024.0, 3)
        write_json_line(
            output_path,
            {
                "timestamp": utc_now_iso(),
                "pid": pid,
                "app_network_kbps": speed_kbps,
                "packet_count": window_packets,
                "byte_count": window_bytes,
            },
        )

    while True:
        timeout = max(window_started_at + interval_sec - loop.time(), 0.0)
        if pending_packet is None:
            pending_packet = asyncio.create_task(anext(packet_iter))
        try:
            done, _ = await asyncio.wait({pending_packet}, timeout=timeout)
        except asyncio.CancelledError:
            if pending_packet is not None:
                pending_packet.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await pending_packet
            raise

        if not done:
            now = loop.time()
            emit_sample(now - window_started_at)
            window_started_at = now
            window_bytes = 0
            window_packets = 0
            continue

        assert pending_packet is not None
        try:
            packet = pending_packet.result()
        except StopAsyncIteration:
            if window_bytes or window_packets == 0:
                emit_sample(loop.time() - window_started_at)
            break
        finally:
            pending_packet = None

        packet_length = int(getattr(packet, "packet_length", 0) or len(getattr(packet, "data", b"")))
        window_bytes += max(packet_length, 0)
        window_packets += 1


async def stream_graphics_metrics(
    service_provider: LockdownServiceProvider,
    pid: int,
    output_path: Path,
) -> None:
    """Graphics samples the device; pid tags the session, it does not filter frames."""
    async with DvtProvider(service_provider) as dvt, Graphics(dvt) as graphics:
        async for event in graphics:
            fps_value, source_key = extract_fps_value(event)
            if fps_value is None:
                continue
            write_json_line(
                output_path,
                {
                    "timestamp": utc_now_iso(),
                    "pid": pid,
                    "app_fps": round(fps_value, 3),
                    "source_key": source_key,
                },
            )


async def stream_sysmon_metrics(service_provider, pid: int, output_path: Path, *, interval_ms: int) -> None:
    if pid <= 0 or interval_ms <= 0:
        raise ValueError("Positive process ID and sample interval required")
    fields = (
        "pid", "name", "uniqueID", "startAbsTime", "cpuTotalUser", "cpuTotalSystem",
        "procAge", "cpuUsage", "physFootprint", "memResidentSize", "threadCount",
    )
    identity = None
    sequence = 0
    async with DvtProvider(service_provider) as dvt:
        async with await Sysmontap.create(dvt, interval=interval_ms) as sysmon:
            async for processes in sysmon.iter_processes():
                received = time.monotonic_ns()
                matches = [row for row in processes if row.get("pid") == pid]
                if len(matches) != 1:
                    raise RuntimeError("Target process missing or ambiguous")
                process = matches[0]
                try:
                    current_identity = process_identity(process)
                except ValueError:
                    current_identity = None
                if identity is not None and current_identity is not None and current_identity != identity:
                    raise RuntimeError("Target process identity changed")
                if current_identity is not None:
                    identity = current_identity
                sequence += 1
                write_json_line(output_path, {
                    **{key: process[key] for key in fields if key in process},
                    "received_monotonic_ns": received,
                    "snapshot_sequence": sequence,
                })


async def async_main(args: argparse.Namespace) -> int:
    if args.command == "network":
        await stream_network_metrics(args.selector, args.device, args.pid, args.output)
        return 0

    service_provider = await resolve_service_provider(args.selector, args.device)
    try:
        if args.command == "graphics":
            await stream_graphics_metrics(service_provider, args.pid, args.output)
        elif args.command == "sysmon":
            await stream_sysmon_metrics(service_provider, args.pid, args.output, interval_ms=args.interval)
        else:
            raise RuntimeError(f"Unsupported command: {args.command}")
    finally:
        close = getattr(service_provider, "close", None)
        if callable(close):
            with contextlib.suppress(Exception):
                await close()
    return 0


def main() -> int:
    args = parse_args()
    return asyncio.run(async_main(args))


if __name__ == "__main__":
    raise SystemExit(main())
