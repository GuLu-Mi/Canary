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


class IOSCollector:
    """Own Instruments streams and recovery; persistence belongs to the runner."""

    PROCESS_STREAM_RETRY_LIMIT = 3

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
        self._core_checked = False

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
        for name in self._ids(stream):
            await self._metric_state(name, state, reason, pid=self.pid, stream=stream, **metadata)

    async def events(self) -> AsyncIterator[CollectionEvent]:
        try:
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
            return await self.adapter.start_sysmon_stream(self.device, self.pid, self.settings.sysmon_interval_ms)
        if stream == "network":
            return await self.adapter.start_network_stream(self.device, self.pid)
        if stream == "graphics":
            return await self.adapter.start_graphics_stream(self.device, self.pid)
        return await self.adapter.start_energy_stream(self.device, self.pid)

    async def _stream_loop(self, stream: str, epoch: int) -> None:
        failures = 0
        interrupted = False
        while not self.stop_event.is_set() and self.pid and epoch == self._epoch:
            handle = None
            produced = False
            try:
                await self._state(stream, "starting")
                handle = await self._open(stream)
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
                        if value is None:
                            continue
                        await self._record_app_energy_sample(max(float(value), 0), extract_energy_gauge_key(payload), payload, key)
                    else:
                        await self._parse(stream, raw)
                    produced = True
                    failures = 0
                if self.stop_event.is_set() or epoch != self._epoch:
                    break
                raise RuntimeError(f"{stream} stream ended unexpectedly")
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                failures += 1
                interrupted = interrupted or produced
                if failures > self.PROCESS_STREAM_RETRY_LIMIT:
                    await self._state(stream, "unsupported", f"{stream} 采集失败: {exc}")
                    return
                await self._state(
                    stream,
                    "gap" if interrupted else "starting",
                    f"{stream}: {exc}; retrying ({failures}/{self.PROCESS_STREAM_RETRY_LIMIT})",
                )
            finally:
                if handle:
                    with contextlib.suppress(Exception):
                        await asyncio.wait_for(handle.stop(), 2)
                self.handles.pop(stream, None)
            await asyncio.sleep(min(0.4 * failures, 1.5))

    async def _parse(self, stream: str, payload: dict[str, Any]) -> None:
        if stream == "sysmon":
            if not self.device.cpu_core_count and not self._core_checked and "cpu" in self.groups:
                self._core_checked = True
                with contextlib.suppress(Exception):
                    hardware = (await self.adapter.get_device_hardware_info(self.device)).get("hardware") or {}
                    self.device.cpu_core_count = hardware.get("numberOfPhysicalCpus") or hardware.get("numberOfCpus")
            raw_cpu = payload.get("cpuUsage")
            if raw_cpu is not None and self.device.cpu_core_count:
                value = float(raw_cpu) / self.device.cpu_core_count
                await self._emit_metric("cpu_usage", value if 0 <= value <= 100 else None, "%", {"rawCpuUsage": raw_cpu})
            elif "cpu" in self.groups:
                await self._metric_state("cpu_usage", "gap", "CPU 核心数或 CPU 数据不可读")
            await self._emit_metric("phys_footprint_mb", mb_from_bytes(payload.get("physFootprint")), "MB", {})
            await self._emit_metric("resident_size_mb", mb_from_bytes(payload.get("memResidentSize")), "MB", {})
        elif stream == "network":
            await self._emit_metric("app_network_kbps", payload.get("app_network_kbps"), "KB/s", {})
        elif stream == "graphics":
            await self._emit_metric("app_fps", payload.get("app_fps"), "FPS", {"coverage": "device_graphics"})

    async def _emit_metric(self, metric_name, value, unit, payload, *, scope="process") -> None:
        if metric_name not in self.definitions or self.pid is None:
            return
        now = time.monotonic_ns()
        previous = self._last_sample_ns.get(metric_name, now)
        ts, elapsed, window = self.clock.stamp(now, now - previous)
        if value is None or not math.isfinite(float(value)) or value < 0:
            await self._metric_state(metric_name, "gap", "指标没有有效数据")
            self._last_sample_ns.pop(metric_name, None)
            return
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
