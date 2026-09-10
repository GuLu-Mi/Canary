from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any, ClassVar

from .adapters.base import (
    AdapterError,
    BaseMobileAdapter,
    DeveloperServicesError,
    JsonlStreamHandle,
    LineStreamHandle,
    StreamHandle,
    TunnelRequiredError,
)
from .chart_metadata import BATTERY_TEMPERATURE_UNAVAILABLE_MESSAGE
from .db import Database
from .event_bus import EventBus
from .presentation import metric_visible
from .reporting import ReportRenderer
from .schemas import DeviceInfo, SessionCreateRequest
from .settings import Settings
from .utils import (
    celsius_from_ios_temperature,
    extract_app_energy_metric,
    extract_energy_gauge_key,
    flatten_numeric,
    mb_from_bytes,
    try_parse_json_line,
    try_parse_python_literal_fragment,
    utc_now_iso,
)

logger = logging.getLogger(__name__)


def _filter_metric_mapping(metrics: dict[str, Any]) -> dict[str, Any]:
    return {metric_name: value for metric_name, value in metrics.items() if metric_visible(metric_name)}


def _metric_event(session_id: str, metric_name: str, value: float | None, unit: str | None, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "metric.sample",
        "session_id": session_id,
        "ts": utc_now_iso(),
        "metric_name": metric_name,
        "value": value,
        "unit": unit,
        "payload": payload,
    }


def _log_event(session_id: str, source: str, message: str, level: str = "INFO", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "log.event",
        "session_id": session_id,
        "ts": utc_now_iso(),
        "source": source,
        "level": level,
        "message": message,
        "payload": payload or {},
    }


def _status_event(session_id: str, status: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "session.event",
        "session_id": session_id,
        "ts": utc_now_iso(),
        "status": status,
        "payload": payload or {},
    }


@dataclass
class SessionRunner:
    PROCESS_STREAM_RETRY_LIMIT: ClassVar[int] = 3
    session_id: str
    request: SessionCreateRequest
    device: DeviceInfo
    settings: Settings
    db: Database
    adapter: BaseMobileAdapter
    event_bus: EventBus
    reports: ReportRenderer
    stop_event: asyncio.Event = field(default_factory=asyncio.Event)
    finished_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None
    pid: int | None = None
    _tasks: list[asyncio.Task[None]] = field(default_factory=list)
    _process_tasks: dict[str, asyncio.Task[None]] = field(default_factory=dict)
    _handles: list[StreamHandle] = field(default_factory=list)
    _process_handles: dict[str, StreamHandle] = field(default_factory=dict)
    _last_alert_at: dict[str, float] = field(default_factory=dict)
    _shutdown_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _streams_shutdown: bool = False
    _process_stream_generation: int = 0
    _process_stream_restart_attempts: dict[str, int] = field(default_factory=dict)
    _process_stream_has_progress: dict[str, bool] = field(default_factory=dict)
    _process_stream_waiting_recovery: set[str] = field(default_factory=set)
    _app_energy_total: float = 0.0
    _app_energy_bucket_key: str | None = None
    _app_energy_bucket_max: float = 0.0
    _app_energy_bucket_payload: dict[str, Any] | None = None
    _last_client_activity_at: float = field(default_factory=time.monotonic)

    async def run(self) -> None:
        self.db.update_session_status(self.session_id, status="starting", started_at=utc_now_iso())
        self.event_bus.publish(self.session_id, _status_event(self.session_id, "starting"))
        try:
            if self.request.bundle_id:
                await self._refresh_pid(required=self._needs_process_bound_metrics())
            if self.request.duration_sec:
                self._tasks.append(asyncio.create_task(self._duration_guard()))
            self._tasks.append(asyncio.create_task(self._client_activity_guard()))

            if "battery" in self.request.metrics:
                self._tasks.append(asyncio.create_task(self._battery_loop()))

            if self.request.bundle_id and self._needs_process_bound_metrics():
                await self._restart_process_bound_streams()
                self._tasks.append(asyncio.create_task(self._pid_watch_loop()))

            self.db.update_session_status(self.session_id, status="running")
            self.event_bus.publish(self.session_id, _status_event(self.session_id, "running", {"pid": self.pid}))
            await self.stop_event.wait()
        except Exception as exc:
            self.db.update_session_status(self.session_id, status="error", ended_at=utc_now_iso(), error_message=str(exc))
            self.db.add_log(self.session_id, "platform", "ERROR", str(exc), {"stage": "session-run"})
            self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", str(exc), "ERROR"))
            self.event_bus.publish(self.session_id, _status_event(self.session_id, "error", {"message": str(exc)}))
            raise
        finally:
            await self._shutdown_streams()
            self.db.flush()  # 确保所有采集数据在 session 结束前写入磁盘

            current = self.db.get_session(self.session_id)
            if current and current["status"] != "error":
                self.db.update_session_status(self.session_id, status="finished", ended_at=utc_now_iso())
                self.event_bus.publish(self.session_id, _status_event(self.session_id, "finished"))
            self.finished_event.set()

            report_path = self.settings.reports_dir / f"{self.session_id}.html"
            try:
                self.reports.render_session_report(self.db, self.session_id, report_path)
                sample_count = self.db.count_metrics(self.session_id)
                self.db.mark_session_report_ready(self.session_id, str(report_path), sample_count=sample_count)
            except Exception as report_exc:
                logger.exception("Failed to render report for session %s", self.session_id)
                self.db.add_log(self.session_id, "platform", "WARNING", f"Failed to render report: {report_exc}")

    def request_stop(self) -> None:
        if self.stop_event.is_set():
            return
        self.db.update_session_status(self.session_id, status="stopping")
        self.event_bus.publish(self.session_id, _status_event(self.session_id, "stopping"))
        self.stop_event.set()

    async def wait_stopped(self, timeout: float = 2.0) -> bool:
        try:
            await asyncio.wait_for(self.finished_event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def stop_live_streams(self) -> None:
        await self._shutdown_streams()

    def _collects_app_energy(self) -> bool:
        return any(metric in {"battery", "energy"} for metric in self.request.metrics)

    def _needs_process_bound_metrics(self) -> bool:
        return any(metric in {"cpu", "memory", "network", "fps"} for metric in self.request.metrics) or self._collects_app_energy()

    async def _duration_guard(self) -> None:
        await asyncio.sleep(self.request.duration_sec or 0)
        self.request_stop()

    def mark_client_activity(self) -> None:
        self._last_client_activity_at = time.monotonic()

    async def _client_activity_guard(self) -> None:
        while not self.stop_event.is_set():
            await asyncio.sleep(max(self.settings.session_client_check_sec, 1))
            if self.stop_event.is_set():
                return
            if self.event_bus.subscriber_count(self.session_id) > 0:
                self.mark_client_activity()
                continue
            inactive_for = time.monotonic() - self._last_client_activity_at
            if inactive_for <= max(self.settings.session_client_timeout_sec, 1):
                continue
            message = "客户端连接已断开且心跳超时，已自动停止采集"
            self.db.add_log(self.session_id, "platform", "WARNING", message, {"stage": "client-activity-guard"})
            self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", message, "WARNING"))
            self.request_stop()
            return

    async def _refresh_pid(self, *, required: bool) -> None:
        if not self.request.bundle_id:
            return
        try:
            pid = await self.adapter.get_process_pid(self.device, self.request.bundle_id)
        except TunnelRequiredError as exc:
            raise RuntimeError(str(exc)) from exc
        except DeveloperServicesError as exc:
            raise RuntimeError(str(exc)) from exc
        self.pid = pid
        self.db.update_session_pid(self.session_id, pid)
        if required and pid is None:
            raise RuntimeError(
                f"无法解析PID： {self.request.bundle_id}， "
                "确保该应用程序已处于前台并正在运行。"
            )

    async def _pid_watch_loop(self) -> None:
        previous_pid = self.pid
        consecutive_errors = 0
        first_iteration = True
        while not self.stop_event.is_set():
            # 首次迭代仅短暂等待（1 秒），后续按正常间隔轮询，
            # 以缩短应用退出到检测的盲区
            if first_iteration:
                await asyncio.sleep(1.0)
                first_iteration = False
            else:
                await asyncio.sleep(self.settings.pid_refresh_seconds)
            if not self.request.bundle_id:
                continue
            try:
                pid = await self.adapter.get_process_pid(self.device, self.request.bundle_id)
                consecutive_errors = 0
            except AdapterError:
                consecutive_errors += 1
                if consecutive_errors >= 3 and previous_pid is not None:
                    # 连续多次查询失败，视为目标应用已退出
                    pid = None
                else:
                    continue
            if pid == previous_pid:
                continue
            if pid is None:
                if previous_pid is not None:
                    await self._notify_pid_lost(previous_pid)
                    previous_pid = None
                continue
            previous_pid = pid
            self.pid = pid
            self.db.update_session_pid(self.session_id, pid)
            self.event_bus.publish(self.session_id, _status_event(self.session_id, "pid-changed", {"pid": pid}))
            msg = f"目标应用已恢复运行 (pid={pid})，进程级指标已恢复采集"
            self.db.add_log(self.session_id, "platform", "INFO", msg)
            self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", msg))
            await self._restart_process_bound_streams()

    async def _restart_process_bound_streams(self) -> None:
        await self._stop_process_bound_streams()
        if self.pid is None:
            return
        generation = self._process_stream_generation
        if "cpu" in self.request.metrics or "memory" in self.request.metrics:
            await self._start_process_stream("sysmon", generation)
            if any(metric in self.request.metrics for metric in {"network", "fps"}) or self._collects_app_energy():
                await asyncio.sleep(0.35)
        if "network" in self.request.metrics:
            await self._start_process_stream("network", generation)
            if "fps" in self.request.metrics or self._collects_app_energy():
                await asyncio.sleep(0.2)
        if "fps" in self.request.metrics:
            await self._start_process_stream("graphics", generation)
            if self._collects_app_energy():
                await asyncio.sleep(0.2)
        if self._collects_app_energy():
            await self._start_process_stream("energy", generation)

    async def _stop_process_bound_streams(self) -> None:
        self._process_stream_generation += 1
        self._process_stream_restart_attempts.clear()
        self._process_stream_has_progress.clear()
        self._process_stream_waiting_recovery.clear()
        tasks = list(self._process_tasks.values())
        handles = list(self._process_handles.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        for handle in handles:
            with contextlib.suppress(Exception):
                await handle.stop()
        self._process_tasks = {}
        self._process_handles = {}

    async def _shutdown_streams(self) -> None:
        async with self._shutdown_lock:
            if self._streams_shutdown:
                return
            self._streams_shutdown = True

            # 1. cancel 所有 tasks
            for task in self._tasks:
                task.cancel()
            for task in self._process_tasks.values():
                task.cancel()

            # 2. 并行等待所有 tasks 取消完成（1.5 秒超时）
            all_tasks = list(self._tasks) + list(self._process_tasks.values())
            if all_tasks:
                try:
                    await asyncio.wait_for(
                        asyncio.gather(*all_tasks, return_exceptions=True),
                        timeout=1.5,
                    )
                except asyncio.TimeoutError:
                    pass

            # 3. 并行终止所有子进程（1.5 秒超时）
            all_handles = list(self._handles) + list(self._process_handles.values())
            if all_handles:

                async def _safe_stop(handle: StreamHandle) -> None:
                    with contextlib.suppress(Exception):
                        await handle.stop()

                try:
                    await asyncio.wait_for(
                        asyncio.gather(*(_safe_stop(h) for h in all_handles)),
                        timeout=1.5,
                    )
                except asyncio.TimeoutError:
                    pass

            # 4. 强制 kill 所有仍存活的子进程
            for handle in all_handles:
                proc = getattr(handle, "process", None)
                if proc is not None and proc.returncode is None:
                    with contextlib.suppress(Exception):
                        proc.kill()

            for stream_name in sorted(self._process_handles):
                self.db.add_metric_stream_event(self.session_id, stream_name, "stopped")

            self._tasks.clear()
            self._process_tasks = {}
            self._handles.clear()
            self._process_handles = {}

    async def _start_process_stream(self, stream_name: str, generation: int) -> None:
        if self.pid is None:
            return
        if stream_name == "sysmon":
            handle = await self.adapter.start_sysmon_stream(self.device, self.pid, self.settings.sysmon_interval_ms)
            task = asyncio.create_task(self._sysmon_loop(handle, generation))
        elif stream_name == "network":
            handle = await self.adapter.start_network_stream(self.device, self.pid)
            task = asyncio.create_task(self._network_loop(handle, generation))
        elif stream_name == "graphics":
            handle = await self.adapter.start_graphics_stream(self.device, self.pid)
            task = asyncio.create_task(self._graphics_loop(handle, generation))
        elif stream_name == "energy":
            handle = await self.adapter.start_energy_stream(self.device, self.pid)
            task = asyncio.create_task(self._energy_loop(handle, generation))
        else:
            raise ValueError(f"Unknown process stream: {stream_name}")
        self._process_handles[stream_name] = handle
        self._process_tasks[stream_name] = task
        self.db.add_metric_stream_event(
            self.session_id,
            stream_name,
            "started",
            {"generation": generation, "pid": self.pid},
        )

    def _record_process_stream_progress(self, stream_name: str) -> None:
        self._process_stream_has_progress[stream_name] = True
        if stream_name in self._process_stream_waiting_recovery:
            self.db.add_metric_stream_event(self.session_id, stream_name, "recovered")
            self._process_stream_waiting_recovery.discard(stream_name)
        self._process_stream_restart_attempts[stream_name] = 0

    def _describe_stream_exit(self, handle: StreamHandle, error: Exception | None = None) -> str:
        details: list[str] = []
        if error is not None:
            details.append(f"error={error}")
        describe_exit = getattr(handle, "describe_exit", None)
        if callable(describe_exit):
            payload = describe_exit() or {}
            returncode = payload.get("returncode")
            if returncode is not None:
                details.append(f"returncode={returncode}")
            recent_output = str(payload.get("recent_output") or "").strip()
            if recent_output:
                compact = recent_output.replace("\n", " | ")
                if len(compact) > 360:
                    compact = f"{compact[:357].rstrip()}..."
                details.append(f"output={compact}")
        return "; ".join(details)

    async def _notify_pid_lost(self, old_pid: int | None) -> None:
        """目标应用退出时：置空 PID、停止所有进程绑定流、通知前端和日志。"""
        # 防止多条路径并发重复触发（_pid_watch_loop 与 _handle_unexpected_process_stream_exit）
        if self.pid is None:
            return
        self.pid = None
        self.db.update_session_pid(self.session_id, None)
        msg = f"目标应用已退出 (pid={old_pid})，进程级指标已暂停采集"
        self.db.add_log(self.session_id, "platform", "WARNING", msg)
        self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", msg, "WARNING"))
        self.event_bus.publish(
            self.session_id,
            _status_event(self.session_id, "pid-lost", {"previous_pid": old_pid}),
        )
        for stream_name in sorted(
            set(self._process_handles) | set(self._process_stream_has_progress) | set(self._process_stream_waiting_recovery)
        ):
            self.db.add_metric_stream_event(
                self.session_id,
                stream_name,
                "pid-lost",
                {"previous_pid": old_pid, "message": msg},
            )
        await self._stop_process_bound_streams()

    async def _handle_unexpected_process_stream_exit(
        self,
        stream_name: str,
        handle: StreamHandle,
        generation: int,
        *,
        error: Exception | None = None,
    ) -> None:
        if self.stop_event.is_set() or self._streams_shutdown or generation != self._process_stream_generation:
            return
        self._process_handles.pop(stream_name, None)
        self._process_tasks.pop(stream_name, None)

        # 流退出时立即检查目标应用是否还在运行，如果已退出则停止所有流
        if self.request.bundle_id and self.pid is not None:
            try:
                current_pid = await self.adapter.get_process_pid(self.device, self.request.bundle_id)
            except Exception:
                current_pid = None
            if current_pid is None:
                await self._notify_pid_lost(self.pid)
                return

        attempt = self._process_stream_restart_attempts.get(stream_name, 0) + 1
        self._process_stream_restart_attempts[stream_name] = attempt

        message = f"{stream_name} stream ended unexpectedly"
        details = self._describe_stream_exit(handle, error)
        if details:
            message = f"{message}; {details}"

        if self._process_stream_has_progress.get(stream_name) and stream_name not in self._process_stream_waiting_recovery:
            self.db.add_metric_stream_event(
                self.session_id,
                stream_name,
                "interrupted",
                {"message": message},
            )
            self._process_stream_waiting_recovery.add(stream_name)

        if attempt > self.PROCESS_STREAM_RETRY_LIMIT or self.pid is None:
            self.db.add_metric_stream_event(
                self.session_id,
                stream_name,
                "failed",
                {"attempt": attempt, "message": message},
            )
            self.db.add_log(self.session_id, "platform", "WARNING", message)
            self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", message, "WARNING"))
            return

        retry_message = f"{message}; retrying ({attempt}/{self.PROCESS_STREAM_RETRY_LIMIT})"
        self.db.add_metric_stream_event(
            self.session_id,
            stream_name,
            "retrying",
            {"attempt": attempt, "message": retry_message},
        )
        self.db.add_log(self.session_id, "platform", "WARNING", retry_message)
        self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", retry_message, "WARNING"))
        await asyncio.sleep(min(0.4 * attempt, 1.5))
        if self.stop_event.is_set() or generation != self._process_stream_generation:
            return
        try:
            await self._start_process_stream(stream_name, generation)
        except Exception as restart_exc:
            restart_message = f"Failed to restart {stream_name} stream: {restart_exc}"
            self.db.add_log(self.session_id, "platform", "ERROR", restart_message)
            self.event_bus.publish(self.session_id, _log_event(self.session_id, "platform", restart_message, "ERROR"))

    async def _emit_metric(
        self,
        metric_name: str,
        value: float | None,
        unit: str | None,
        payload: dict[str, Any],
        *,
        scope: str = "session",
    ) -> None:
        # 进程级指标：当目标应用已退出（pid 为 None）时，跳过写入和推送
        if scope == "process" and self.pid is None:
            return
        self.db.add_metric(self.session_id, metric_name, scope, value, unit, payload)
        self.event_bus.publish(self.session_id, _metric_event(self.session_id, metric_name, value, unit, payload))
        await self._check_alert(metric_name, value, payload)

    async def _check_alert(self, metric_name: str, value: float | None, payload: dict[str, Any]) -> None:
        threshold = self.request.thresholds.get(metric_name)
        if threshold is None or value is None or value <= threshold:
            return
        now = asyncio.get_running_loop().time()
        last = self._last_alert_at.get(metric_name, 0.0)
        if now - last < 10:
            return
        self._last_alert_at[metric_name] = now
        message = f"{metric_name} exceeded threshold {threshold}: {value}"
        self.db.add_alert(self.session_id, "warning", metric_name, message, payload)
        self.event_bus.publish(
            self.session_id,
            {
                "type": "alert.event",
                "session_id": self.session_id,
                "ts": utc_now_iso(),
                "level": "warning",
                "metric_name": metric_name,
                "message": message,
                "payload": payload,
            },
        )

    async def _fetch_cpu_core_count(self) -> int | None:
        """尝试获取并持久化设备 CPU 核心数（需要 DVT 通道已建立）。"""
        try:
            hw_info = await self.adapter.get_device_hardware_info(self.device)
            hw = hw_info.get("hardware") or {}
            core_count = hw.get("numberOfPhysicalCpus") or hw.get("numberOfCpus")
            if isinstance(core_count, int) and core_count > 0:
                self.device.cpu_core_count = core_count
                self.db.upsert_devices([self.device])
                logger.info("Device %s CPU core count: %d", self.device.udid, core_count)
                return core_count
            logger.warning(
                "Device %s: no recognizable CPU core count field, keys=%s",
                self.device.udid, list(hw.keys()),
            )
        except Exception as exc:
            logger.warning("Failed to get CPU core count for %s: %s", self.device.udid, exc)
        return None

    async def _battery_loop(self) -> None:
        previous_state = "waiting"
        self.db.add_metric_stream_event(self.session_id, "battery", "started")
        while not self.stop_event.is_set():
            message = None
            try:
                snapshot = await self.adapter.get_battery_snapshot(self.device)
                temp_c = celsius_from_ios_temperature(snapshot.get("Temperature"))
                state = "collecting" if temp_c is not None else "unavailable"
                if state == "unavailable":
                    message = BATTERY_TEMPERATURE_UNAVAILABLE_MESSAGE
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                state = "failed"
                message = f"电池温度采集失败，正在重试：{exc}"

            if state != previous_state:
                if state != "collecting" or previous_state != "waiting":
                    payload = {"metric_name": "battery_temp_c"}
                    if message:
                        payload["message"] = message
                    event_type = "recovered" if state == "collecting" else state
                    self.db.add_metric_stream_event(self.session_id, "battery", event_type, payload)
                    if message:
                        log_message = "电池诊断未返回有效的 Temperature 字段，无法获取实时电池温度。" if state == "unavailable" else message
                        level = "WARNING" if state == "unavailable" else "ERROR"
                        log_payload = {**payload, "stream_name": "battery", "event_type": event_type}
                        self.db.add_log(self.session_id, "battery", level, log_message, log_payload)
                        self.event_bus.publish(self.session_id, _log_event(self.session_id, "battery", log_message, level, log_payload))
                previous_state = state

            if state == "collecting":
                await self._emit_metric("battery_temp_c", float(temp_c), "C", snapshot, scope="device")
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.stop_event.wait(), timeout=1.0)

    async def _sysmon_loop(self, handle: JsonlStreamHandle, generation: int) -> None:
        stream_error: Exception | None = None
        cpu_core_count = self.device.cpu_core_count
        try:
            async for sample in handle.iter_objects():
                self._record_process_stream_progress("sysmon")

                # 首次收到数据时获取 CPU 核心数（此时 DVT 通道已确认可用）
                if cpu_core_count is None:
                    cpu_core_count = await self._fetch_cpu_core_count() or 0

                cpu = sample.get("cpuUsage")
                phys = mb_from_bytes(sample.get("physFootprint"))
                resident = mb_from_bytes(sample.get("memResidentSize"))
                if "cpu" in self.request.metrics:
                    cpu_value: float | None = None
                    emit_sample = sample
                    if cpu is not None:
                        raw_cpu = float(cpu)
                        if cpu_core_count and cpu_core_count > 0:
                            cpu_value = min(raw_cpu / cpu_core_count, 100.0)
                            emit_sample = {**sample, "rawCpuUsage": raw_cpu}
                        else:
                            cpu_value = raw_cpu
                    await self._emit_metric("cpu_usage", cpu_value, "%", emit_sample, scope="process")
                if "memory" in self.request.metrics:
                    await self._emit_metric(
                        "phys_footprint_mb",
                        float(phys) if phys is not None else None,
                        "MB",
                        sample,
                        scope="process",
                    )
                    await self._emit_metric(
                        "resident_size_mb",
                        float(resident) if resident is not None else None,
                        "MB",
                        sample,
                        scope="process",
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stream_error = exc
        finally:
            await self._handle_unexpected_process_stream_exit("sysmon", handle, generation, error=stream_error)

    async def _network_loop(self, handle: JsonlStreamHandle, generation: int) -> None:
        stream_error: Exception | None = None
        try:
            async for sample in handle.iter_objects():
                # 当目标应用已退出（pid 为 None）时，主动终止循环
                if self.pid is None:
                    break
                self._record_process_stream_progress("network")
                value = sample.get("app_network_kbps")
                await self._emit_metric(
                    "app_network_kbps",
                    float(value) if value is not None else None,
                    "KB/s",
                    sample,
                    scope="process",
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stream_error = exc
        finally:
            await self._handle_unexpected_process_stream_exit("network", handle, generation, error=stream_error)

    async def _graphics_loop(self, handle: JsonlStreamHandle, generation: int) -> None:
        stream_error: Exception | None = None
        try:
            async for sample in handle.iter_objects():
                # Graphics DVT 是设备级服务，不按进程过滤；
                # 当目标应用已退出（pid 为 None）时，主动终止循环避免持续上报系统帧率
                if self.pid is None:
                    break
                self._record_process_stream_progress("graphics")
                value = sample.get("app_fps")
                await self._emit_metric(
                    "app_fps",
                    float(value) if value is not None else None,
                    "FPS",
                    sample,
                    scope="process",
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stream_error = exc
        finally:
            await self._handle_unexpected_process_stream_exit("graphics", handle, generation, error=stream_error)

    async def _energy_loop(self, handle: LineStreamHandle, generation: int) -> None:
        stream_error: Exception | None = None
        try:
            async for line in handle.iter_lines():
                self._record_process_stream_progress("energy")
                if self.stop_event.is_set():
                    break
                payload = try_parse_json_line(line) or try_parse_python_literal_fragment(line)
                if payload is None:
                    self.db.add_log(self.session_id, "energy", "INFO", line)
                    self.event_bus.publish(self.session_id, _log_event(self.session_id, "energy", line))
                    continue
                if self._collects_app_energy():
                    app_energy, source_key = extract_app_energy_metric(payload)
                    if app_energy is not None:
                        raw_energy = max(float(app_energy), 0.0)
                        gauge_key = extract_energy_gauge_key(payload)
                        await self._record_app_energy_sample(raw_energy, gauge_key, payload, source_key)
                if "energy" in self.request.metrics:
                    numeric = flatten_numeric("energy", payload)
                    for metric_name, value in numeric.items():
                        await self._emit_metric(metric_name, value, None, {"raw": payload}, scope="process")
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            stream_error = exc
        finally:
            await self._flush_pending_app_energy(emit_event=not self.stop_event.is_set())
            await self._handle_unexpected_process_stream_exit("energy", handle, generation, error=stream_error)

    async def _record_app_energy_sample(
        self,
        raw_value: float,
        gauge_key: str | None,
        payload: Any,
        source_key: str | None,
    ) -> None:
        metric_payload = {
            "raw": payload,
            "source_key": source_key,
            "gauge_key": gauge_key,
            "raw_value": raw_value,
        }
        if not gauge_key:
            self._app_energy_total += raw_value
            await self._emit_metric(
                "app_energy_impact",
                self._app_energy_total,
                None,
                {**metric_payload, "cumulative_value": self._app_energy_total},
                scope="process",
            )
            return

        if self._app_energy_bucket_key is None:
            self._app_energy_bucket_key = gauge_key
            self._app_energy_bucket_max = raw_value
            self._app_energy_bucket_payload = metric_payload
            return

        if self._app_energy_bucket_key != gauge_key:
            await self._flush_pending_app_energy()
            self._app_energy_bucket_key = gauge_key
            self._app_energy_bucket_max = raw_value
            self._app_energy_bucket_payload = metric_payload
            return

        if raw_value >= self._app_energy_bucket_max:
            self._app_energy_bucket_max = raw_value
            self._app_energy_bucket_payload = metric_payload

    async def _flush_pending_app_energy(self, *, emit_event: bool = True) -> None:
        if self._app_energy_bucket_key is None:
            return
        self._app_energy_total += self._app_energy_bucket_max
        payload = {
            **(self._app_energy_bucket_payload or {}),
            "cumulative_value": self._app_energy_total,
        }
        self._app_energy_bucket_key = None
        self._app_energy_bucket_max = 0.0
        self._app_energy_bucket_payload = None

        if emit_event and self.pid is not None:
            await self._emit_metric(
                "app_energy_impact",
                self._app_energy_total,
                None,
                payload,
                scope="process",
            )
            return

        self.db.add_metric(self.session_id, "app_energy_impact", "process", self._app_energy_total, None, payload)
