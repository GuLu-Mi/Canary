from __future__ import annotations

import asyncio
import contextlib
import math
import time
from typing import AsyncIterator, Any

from ..adapters.base import BaseMobileAdapter, StreamHandle
from ..schemas import CapturePlan, CollectionEvent, CollectionSample, CollectionStateEvent
from ..settings import Settings
from ..utils import (
    extract_app_energy_metric,
    extract_energy_gauge_key,
    mb_from_bytes,
    try_parse_json_line,
    try_parse_python_literal_fragment,
)
from .clock import CollectionClock
from .ios_cpu import compute_ios_cpu_window, parse_ios_cpu_counters


class IOSCollector:
    """Own Instruments streams and recovery; persistence belongs to the runner."""

    PROCESS_STREAM_RETRY_DELAYS = (0.4, 0.8, 1.5, 5, 10, 30)

    def __init__(self, plan: CapturePlan, adapter: BaseMobileAdapter, settings: Settings):
        self.plan, self.adapter, self.settings = plan, adapter, settings
        self.device = plan.device
        self.pid = plan.target.pid
        self.clock = CollectionClock()
        self.definitions = {d.metric_id: d for d in plan.definitions}
        self.groups = {d.group for d in plan.definitions}
        self.tasks: dict[str, asyncio.Task] = {}
        self.handles: dict[str, StreamHandle] = {}
        self.queue: asyncio.Queue[CollectionEvent] = asyncio.Queue(maxsize=2048)
        self.stop_event = asyncio.Event()
        self._stop_lock = asyncio.Lock()
        self._epoch = 0
        self._metric_epochs = {name: 0 for name in self.definitions}
        self._terminal = []
        self._cleanup_complete = asyncio.Event()
        self._last_sample_ns: dict[str, int] = {}
        self._app_energy_total = 0.0
        self._app_energy_bucket_key = None
        self._app_energy_bucket_max = 0.0
        self._app_energy_bucket_payload = None
        self._cpu_previous = None
        self._cpu_sequence = 0
        self._cpu_problem = None
        self._cpu_missing_fields = 0
        self._cpu_core_task = None
        self._sysmon_opened = False

    def _ids(self, stream: str) -> list[str]:
        groups = {"sysmon": {"cpu", "memory"}, "network": {"network"}, "graphics": {"fps"}, "energy": {"energy"}}
        return [d.metric_id for d in self.definitions.values() if d.group in groups.get(stream, self.groups)]

    async def _enqueue(self, event):
        if self.stop_event.is_set():
            self._terminal.append(event)
        else:
            await self.queue.put(event)

    async def _metric_state(self, metric_id, state, reason=None, **metadata):
        if state in {"gap", "waiting_target", "unsupported"}:
            self._last_sample_ns.pop(metric_id, None)
            self._metric_epochs[metric_id] += 1
            if metric_id == "cpu_usage":
                self._cpu_previous = None
        ts, elapsed, _ = self.clock.stamp()
        await self._enqueue(
            CollectionStateEvent(
                metric_ids=[metric_id],
                ts=ts,
                elapsed_sec=elapsed,
                state=state,
                reason=reason,
                source_epoch=self._metric_epochs[metric_id],
                metadata=metadata,
            )
        )

    async def _state(self, stream: str, state: str, reason: str | None = None, **metadata) -> None:
        if stream in {"sysmon", "all"} and state in {"gap", "waiting_target", "unsupported"}:
            self._cpu_sequence = 0
        for name in self._ids(stream):
            await self._metric_state(name, state, reason, pid=self.pid, stream=stream, **metadata)

    async def events(self) -> AsyncIterator[CollectionEvent]:
        try:
            if "cpu" in self.groups:
                self._cpu_core_task = asyncio.create_task(self._ensure_cpu_core_count())
            await self._start_streams()
            self.tasks["pid_watch"] = asyncio.create_task(self._pid_watch())
            while not self._cleanup_complete.is_set() or not self.queue.empty():
                try:
                    event = await asyncio.wait_for(self.queue.get(), 0.25)
                except asyncio.TimeoutError:
                    watch = self.tasks.get("pid_watch")
                    if watch and watch.done() and not watch.cancelled() and watch.exception():
                        raise watch.exception()
                    continue
                yield event
            for event in self._terminal:
                yield event
        finally:
            await self.stop()

    async def _start_streams(self) -> None:
        streams = [name for name in ("sysmon", "network", "graphics", "energy") if self._ids(name)]
        for index, stream in enumerate(streams):
            if self.stop_event.is_set():
                return
            if index:
                await asyncio.sleep(0.25)
            self.tasks[stream] = asyncio.create_task(self._stream_loop(stream, self._epoch))

    async def _open(self, stream: str) -> StreamHandle:
        if stream == "sysmon":
            if self._sysmon_opened:
                resolved = await self.adapter.get_process_pid(self.device, self.plan.app.app_id)
                if resolved != self.pid:
                    raise RuntimeError("Target application PID changed; waiting for target refresh")
            self._sysmon_opened = True
            return await self.adapter.start_sysmon_stream(self.device, self.pid, self.settings.sysmon_interval_ms)
        if stream == "network":
            return await self.adapter.start_network_stream(self.device, self.pid)
        if stream == "graphics":
            return await self.adapter.start_graphics_stream(self.device, self.pid)
        return await self.adapter.start_energy_stream(self.device, self.pid)

    async def _stream_loop(self, stream: str, epoch: int) -> None:
        failures = 0
        while not self.stop_event.is_set() and self.pid and epoch == self._epoch:
            handle = None
            try:
                await self._state(stream, "starting")
                handle = await self._open(stream)
                if stream == "sysmon":
                    self._cpu_previous = None
                    self._cpu_sequence = 0
                self.handles[stream] = handle
                iterator = handle.iter_lines() if stream == "energy" else handle.iter_objects()
                async for raw in iterator:
                    if self.stop_event.is_set() or epoch != self._epoch or not self.pid:
                        break
                    if stream == "energy":
                        payload = try_parse_json_line(raw) or try_parse_python_literal_fragment(raw)
                        if payload is None:
                            continue
                        value, key = extract_app_energy_metric(payload)
                        if value is None or not math.isfinite(float(value)):
                            continue
                        await self._record_app_energy_sample(max(float(value), 0), extract_energy_gauge_key(payload), payload, key)
                        valid = True
                    else:
                        valid = await self._parse(stream, raw)
                    if valid:
                        failures = 0
                if self.stop_event.is_set() or epoch != self._epoch:
                    break
                raise RuntimeError(f"{stream} stream ended unexpectedly")
            except asyncio.CancelledError:
                raise
            except NotImplementedError as exc:
                await self._state(stream, "unsupported", f"{stream} 采集不可用: {exc}")
                return
            except Exception as exc:
                failures += 1
                delay = self.PROCESS_STREAM_RETRY_DELAYS[min(failures - 1, len(self.PROCESS_STREAM_RETRY_DELAYS) - 1)]
                if stream == "energy":
                    await self._flush_pending_app_energy()
                await self._state(
                    stream,
                    "gap",
                    f"{stream}: {exc}; retrying in {delay:g}s (attempt {failures})",
                    retry_count=failures,
                    next_retry_sec=delay,
                    next_retry_monotonic_ns=time.monotonic_ns() + round(delay * 1_000_000_000),
                )
            finally:
                if handle:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(handle.stop(), 2)
                self.handles.pop(stream, None)
            await self._wait_for_stream_retry(delay)

    async def _wait_for_stream_retry(self, delay):
        try:
            await asyncio.wait_for(self.stop_event.wait(), delay)
        except TimeoutError:
            pass

    async def _parse(self, stream: str, payload: dict[str, Any]) -> bool:
        produced = False
        if stream == "sysmon":
            if "cpu" in self.groups:
                produced = await self._parse_cpu(payload)
            produced = await self._emit_metric("phys_footprint_mb", mb_from_bytes(payload.get("physFootprint")), "MiB", {}) or produced
            produced = await self._emit_metric("resident_size_mb", mb_from_bytes(payload.get("memResidentSize")), "MiB", {}) or produced
        elif stream == "network":
            produced = await self._emit_metric("app_network_kbps", payload.get("app_network_kbps"), "KiB/s", {})
        elif stream == "graphics":
            produced = await self._emit_metric("app_fps", payload.get("app_fps"), "FPS", {"coverage": "device_graphics"})
        return produced

    async def _cpu_gap(self, reason, *, state="gap", **metadata):
        self._cpu_previous = None
        problem = (state, reason)
        if self._cpu_problem != problem:
            self._cpu_problem = problem
            await self._metric_state("cpu_usage", state, reason, **metadata)

    async def _wait_for_cpu_retry(self, delay):
        try:
            await asyncio.wait_for(self.stop_event.wait(), delay)
        except TimeoutError:
            pass

    async def _ensure_cpu_core_count(self):
        if type(self.device.cpu_core_count) is int and self.device.cpu_core_count > 0:
            return
        await self._metric_state("cpu_usage", "starting", "正在读取 CPU 核心数")
        delays = (1, 2, 5, 10, 30)
        attempt = 0
        while not self.stop_event.is_set():
            try:
                info = await self.adapter.get_device_hardware_info(self.device)
                hardware = info.get("hardware") or {}
                cores = next((hardware.get(key) for key in ("numberOfPhysicalCpus", "numberOfCpus")
                              if type(hardware.get(key)) is int and hardware[key] > 0), None)
                if cores is not None and not self.stop_event.is_set():
                    self.device.cpu_core_count = cores
                    self._cpu_previous = None
                    self._cpu_sequence = 0
                    self._cpu_problem = None
                    await self._metric_state("cpu_usage", "starting", "CPU 核心数已读取，正在建立采样基线", cpu_core_count=cores)
                    return
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
            delay = delays[min(attempt, len(delays) - 1)]
            await self._cpu_gap(
                "CPU 核心数暂不可读，正在重试", retry_count=attempt + 1, next_retry_sec=delay,
                next_retry_monotonic_ns=time.monotonic_ns() + delay * 1_000_000_000,
            )
            await self._wait_for_cpu_retry(delay)
            attempt += 1

    async def _parse_cpu(self, payload) -> bool:
        cores = self.device.cpu_core_count
        if type(cores) is not int or cores <= 0:
            # The independent hardware task owns retry state and timing metadata.
            self._cpu_previous = None
            return False
        sequence = payload.get("snapshot_sequence")
        at = payload.get("received_monotonic_ns")
        if type(sequence) is not int or sequence <= self._cpu_sequence or type(at) is not int or at < self.clock.start_monotonic_ns:
            await self._cpu_gap("cpu_record_invalid")
            return False
        if self._cpu_sequence and sequence != self._cpu_sequence + 1:
            await self._cpu_gap("cpu_record_missing")
        self._cpu_sequence = sequence
        try:
            current = parse_ios_cpu_counters(payload)
            if current.pid != self.pid:
                raise ValueError("cpu_identity_changed")
        except ValueError as exc:
            self._cpu_missing_fields += 1
            await self._cpu_gap(str(exc), state="unsupported" if self._cpu_missing_fields >= 3 else "gap")
            return False
        self._cpu_missing_fields = 0
        previous = self._cpu_previous
        self._cpu_previous = current
        if previous is None:
            return True
        try:
            window = compute_ios_cpu_window(
                previous, current, cores, max(5_000_000_000, self.settings.sysmon_interval_ms * 3_000_000),
            )
        except ValueError as exc:
            await self._cpu_gap(str(exc))
            return False
        self._cpu_problem = None
        return await self._emit_metric("cpu_usage", window.value, "%", {
            "rawCpuUsage": payload.get("cpuUsage"), "cpu_core_count": cores,
            "cpuTotalUser": current.user_ns, "cpuTotalSystem": current.system_ns,
            "procAge": current.age_ns, "process_identity": current.identity,
            "clock_alignment": "host_receive", "snapshot_sequence": sequence,
        }, at_monotonic_ns=at, window_ns=window.window_ns)

    async def _emit_metric(self, metric_name, value, unit, payload, *, scope="process", at_monotonic_ns=None, window_ns=None) -> bool:
        if metric_name not in self.definitions or self.pid is None:
            return False
        now = time.monotonic_ns() if at_monotonic_ns is None else at_monotonic_ns
        previous = self._last_sample_ns.get(metric_name, now)
        ts, elapsed, window = self.clock.stamp(now, now - previous if window_ns is None else window_ns)
        if value is None or not math.isfinite(float(value)) or value < 0:
            await self._metric_state(metric_name, "gap", "指标没有有效数据")
            self._last_sample_ns.pop(metric_name, None)
            return False
        self._last_sample_ns[metric_name] = now
        await self._enqueue(
            CollectionSample(
                metric_id=metric_name,
                ts=ts,
                elapsed_sec=elapsed,
                window_sec=window,
                value=float(value),
                source_epoch=self._metric_epochs[metric_name],
                metadata={**payload, "pid": self.pid},
            )
        )
        return True

    async def _pid_watch(self) -> None:
        first = True
        errors = 0
        while not self.stop_event.is_set():
            await asyncio.sleep(1 if first else max(0.1, self.settings.pid_refresh_seconds))
            first = False
            try:
                pid = await self.adapter.get_process_pid(self.device, self.plan.app.app_id)
                errors = 0
            except Exception:
                errors += 1
                if errors < 3:
                    continue
                pid = None
            if pid == self.pid:
                continue
            await self._cancel_streams()
            await self._flush_pending_app_energy()
            old_pid = self.pid
            self.pid = pid
            self._epoch += 1
            self._last_sample_ns.clear()
            if pid is None:
                await self._state("all", "waiting_target", "目标应用已退出，等待重新打开", previous_pid=old_pid)
            else:
                await self._state("all", "gap", "目标应用已恢复运行，重新建立采样基线", previous_pid=old_pid)
                await self._start_streams()

    async def _cancel_streams(self) -> None:
        tasks = [task for name, task in self.tasks.items() if name != "pid_watch"]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks = {name: task for name, task in self.tasks.items() if name == "pid_watch"}

    async def stop(self) -> None:
        async with self._stop_lock:
            self.stop_event.set()
            if self._cpu_core_task is not None:
                self._cpu_core_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await self._cpu_core_task
                self._cpu_core_task = None
            watch = self.tasks.pop("pid_watch", None)
            if watch:
                watch.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await watch
            await self._cancel_streams()
            await self._flush_pending_app_energy()
            self.tasks.clear()
            self._cleanup_complete.set()

    async def _record_app_energy_sample(self, raw_value, gauge_key, payload, source_key):
        metric_payload = {"source_key": source_key, "gauge_key": gauge_key, "raw_value": raw_value}
        if not gauge_key:
            self._app_energy_total += raw_value
            await self._emit_metric("app_energy_impact", self._app_energy_total, None, metric_payload)
            return
        if self._app_energy_bucket_key is not None and self._app_energy_bucket_key != gauge_key:
            await self._flush_pending_app_energy()
        self._app_energy_bucket_key = gauge_key
        if self._app_energy_bucket_payload is None or raw_value >= self._app_energy_bucket_max:
            self._app_energy_bucket_max = raw_value
            self._app_energy_bucket_payload = metric_payload

    async def _flush_pending_app_energy(self):
        if self._app_energy_bucket_key is None:
            return
        self._app_energy_total += self._app_energy_bucket_max
        payload = {**(self._app_energy_bucket_payload or {}), "cumulative_value": self._app_energy_total}
        self._app_energy_bucket_key = None
        self._app_energy_bucket_max = 0.0
        self._app_energy_bucket_payload = None
        await self._emit_metric("app_energy_impact", self._app_energy_total, None, payload)
