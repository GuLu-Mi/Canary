"""One session, independent bounded samplers; unavailable values are state events."""

from __future__ import annotations
import asyncio
import time
from ..schemas import CollectionSample, CollectionStateEvent
from ..adapters.adb import checked
from .clock import CollectionClock
from .android_proc import (
    AndroidProcessSnapshot,
    build_process_snapshot_command,
    parse_process_snapshot,
    parse_process_stat,
    parse_pss_kib,
    parse_memory_breakdown,
)
from .android_screen import ScreenFrameSource, ScreenFrameUnavailableError, ScreenFrameCleanupError
from .android_network import NETWORK_COMMANDS, parse_uid_totals, uid_rate_kibps


class AndroidCollector:
    RETRY_DELAYS = (1, 2, 5, 10, 30)

    def __init__(self, plan, adb, serial, *, resolve_target=None, validate_identity=None):
        self.plan = plan
        self.adb = adb
        self.serial = serial
        self.resolve_target = resolve_target
        self.validate_identity = validate_identity
        self.clock = CollectionClock()
        self._queue = asyncio.Queue(maxsize=2048)
        self._tasks = []
        self._closing = asyncio.Event()
        self._terminal = []
        self._fatal = None
        self._stop_task = None
        self._stopped = False
        self._started = False
        self._epoch = 0
        self._target = plan.target
        self._ids = {d.metric_id for d in plan.definitions}
        self._source_epochs = dict.fromkeys(self._ids, 0)
        self._disabled_ids = set(plan.unavailable_metrics)
        self._cpu_previous = None
        self._network_previous = None
        self._network_source = None
        self._network_retry_at = 0.0
        self._collecting = set()
        self._target_lock = asyncio.Lock()
        self._boot_id = None
        self._screen_source = None
        self._screen_task = None

    async def _enqueue(self, event):
        if self._stopped:
            # Flush buffered screen windows independently of a full data queue.
            self._terminal.append(event)
        else:
            await self._queue.put(event)

    async def _state(self, ids, state, reason=None, **metadata):
        if state not in {"unsupported", "stopped"}:
            ids = set(ids) - self._disabled_ids
        if not ids:
            return
        if state != "collecting":
            self._collecting.difference_update(ids)
        ts, elapsed, _ = self.clock.stamp()
        by_epoch = {}
        for metric_id in ids:
            by_epoch.setdefault(self._source_epochs[metric_id], []).append(metric_id)
        for epoch, metric_ids in by_epoch.items():
            await self._enqueue(
                CollectionStateEvent(
                    metric_ids=metric_ids,
                    ts=ts,
                    elapsed_sec=elapsed,
                    state=state,
                    reason=reason,
                    source_epoch=epoch,
                    metadata=metadata,
                )
            )

    def _advance_epoch(self, ids):
        # Allocate a generation once, then assign it only to affected sources.
        self._epoch += 1
        for metric_id in ids:
            self._source_epochs[metric_id] = self._epoch

    async def _disable(self, ids, reason):
        self._disabled_ids.update(ids)
        await self._state(ids, "unsupported", reason)

    async def _sample(self, id, value, at, window, **metadata):
        if id not in self._ids or id in self._disabled_ids:
            return
        if id not in self._collecting:
            await self._state([id], "collecting")
            self._collecting.add(id)
        ts, elapsed, seconds = self.clock.stamp(at, max(0, window))
        await self._enqueue(
            CollectionSample(
                metric_id=id,
                ts=ts,
                elapsed_sec=elapsed,
                window_sec=seconds,
                value=value,
                quality="valid",
                source_epoch=self._source_epochs[id],
                metadata=metadata,
            )
        )

    async def _read(self, args, timeout=4, max_bytes=2_000_000):
        return checked(await self.adb.shell(self.serial, args, timeout_sec=timeout, max_bytes=max_bytes))

    async def _wait_for_retry(self, delay):
        if not self._stopped:
            try:
                await asyncio.wait_for(self._closing.wait(), delay)
            except TimeoutError:
                pass

    async def _periodic(self, ids, interval, callback, *, emit_starting=True):
        failures = 0
        next_run = time.monotonic()
        if emit_starting:
            await self._state(ids, "starting")
        while not self._stopped:
            try:
                await callback()
                failures = 0
            except asyncio.CancelledError:
                raise
            except (RuntimeError, OSError, ValueError, IndexError) as exc:
                message = str(exc)
                if "android_cpu_usage" in ids:
                    had_cpu_baseline = self._cpu_previous is not None
                    self._cpu_previous = None
                    if had_cpu_baseline:
                        self._advance_epoch({"android_cpu_usage"})
                if any(x.startswith("android_uid_") for x in ids):
                    self._network_previous = None
                if "采集目标身份已改变" in message:
                    await self._state(self._ids, "gap", message)
                    self._fatal = self._fatal or exc
                    self._closing.set()
                    return
                if any(
                    s in message.lower()
                    for s in (
                        "device offline",
                        "no devices",
                        "device not found",
                        "disconnected",
                    )
                ):
                    await self._state(ids, "gap", "设备连接已断开，请检查 USB 连接")
                    self._fatal = self._fatal or exc
                    self._closing.set()
                    return
                permission = any(s in message.lower() for s in ("permission denied", "not permitted"))
                target_ready = None
                if ids & {"android_cpu_usage", "android_rss_mib", "android_pss_mib"}:
                    target_ready = await self._refresh_target(ids)
                failures += 1
                reason = "系统暂未允许读取这项数据，正在重试" if permission else "暂时无法读取这项数据，正在重试"
                if target_ready is False:
                    reason = "暂未找到应用进程，请在手机上打开目标应用"
                delay = self.RETRY_DELAYS[min(failures - 1, len(self.RETRY_DELAYS) - 1)]
                await self._state(ids, "gap", reason, detail=message[:160], next_retry_sec=delay)
            delay = interval if failures == 0 else self.RETRY_DELAYS[min(failures - 1, len(self.RETRY_DELAYS) - 1)]
            next_run += delay
            now = time.monotonic()
            if next_run < now:
                next_run = now + delay
            await asyncio.sleep(max(0, next_run - now))

    async def _refresh_target(self, ids):
        ids = set(ids) - {"android_screen_fps"}
        if self.resolve_target is None:
            return
        async with self._target_lock:
            try:
                replacement = await self.resolve_target()
            except (RuntimeError, OSError, ValueError):
                return
            if replacement is None:
                await self._state(ids, "waiting_target", "正在等待应用运行，请在手机上打开目标应用")
                return False
            if (replacement.pid, replacement.starttime) != (
                self._target.pid,
                self._target.starttime,
            ):
                self._target = replacement
                self._cpu_previous = None
                app_ids = self._ids - {"android_screen_fps"}
                self._advance_epoch(app_ids)
                self._network_previous = None
                await self._state(app_ids, "gap", "已找到应用进程，正在继续采集", pid=replacement.pid)
            return True

    async def _process_ready(self, ids):
        if not self._target.pid:
            await self._refresh_target(ids)
        return bool(self._target.pid)

    async def _read_process_snapshot(self, pid):
        started = time.monotonic_ns()
        result = await self.adb.shell(
            self.serial,
            build_process_snapshot_command(pid),
            timeout_sec=4,
            max_bytes=256 * 1024,
        )
        ended = time.monotonic_ns()
        detail = (result.stdout + "\n" + result.stderr).strip()[:500]
        transport_text = detail.lower()
        if result.returncode or any(
            marker in transport_text
            for marker in (
                "device offline",
                "no devices",
                "device not found",
                "disconnected",
                "unauthorized",
                "can't find service",
            )
        ):
            raise RuntimeError(detail or f"ADB command failed with exit code {result.returncode}")
        return (
            parse_process_snapshot(result.stdout),
            (started + ended) // 2,
            (ended - started) / 1_000_000_000,
        )

    async def _cpu_gap(self, reason, *, baseline=None, unreadable=False):
        metric_id = "android_cpu_usage"
        self._cpu_previous = baseline
        self._advance_epoch({metric_id})
        if unreadable:
            await self._state([metric_id], "gap", "CPU 计数暂不可读，正在重试；其他指标继续采集")
        else:
            await self._state([metric_id], "gap", reason)

    def _snapshot_cpu_error(self, snapshot: AndroidProcessSnapshot):
        cpu_sections = {
            "boot_id",
            "uptime_before",
            "total_stat_before",
            "total_stat_after",
            "uptime_after",
        }
        messages = "\n".join(
            snapshot.section_errors.get(name, "") for name in cpu_sections
        ).lower()
        if any(word in messages for word in ("permission denied", "not permitted")):
            return "permission"
        if snapshot.boot_id is None:
            return "cpu_boot_identity_missing"
        if snapshot.uptime_before_ns is None or snapshot.uptime_after_ns is None:
            return "cpu_uptime_unavailable"
        if snapshot.total_before is None or snapshot.total_after is None:
            return "cpu_counters_unavailable"
        if snapshot.uptime_after_ns < snapshot.uptime_before_ns:
            return "cpu_uptime_not_increasing"
        if snapshot.total_after < snapshot.total_before:
            return "cpu_counter_reset"
        if snapshot.process_after.process_ticks < snapshot.process_before.process_ticks:
            return "invalid_cpu_window"
        interval_ns = self.plan.intervals_ms.get("cpu", 1000) * 1_000_000
        skew_limit_ns = min(100_000_000, interval_ns // 10)
        if snapshot.snapshot_span_ns + 20_000_000 > skew_limit_ns:
            return "cpu_snapshot_skew"
        return None

    async def _proc(self):
        ids = self._ids & {"android_cpu_usage", "android_rss_mib"}
        if not await self._process_ready(ids):
            return
        target = self._target
        snapshot, at, command_duration_sec = await self._read_process_snapshot(target.pid)
        try:
            before = snapshot.process_before
            after = snapshot.process_after
            if before is None or after is None:
                raise ValueError("Process exited or identity unavailable")
            if before.pid != target.pid or after.pid != target.pid:
                raise ValueError("Process identity changed")
            if snapshot.uid != target.uid:
                raise ValueError("Process identity changed: UID")
            if before.starttime != after.starttime or (target.starttime is not None and before.starttime != target.starttime):
                raise ValueError("Process identity changed")
        except (ValueError, IndexError):
            self._cpu_previous = None
            if "android_cpu_usage" in ids:
                self._advance_epoch({"android_cpu_usage"})
            await self._state(ids, "gap", "暂时无法确认应用进程身份，正在重新读取")
            raise
        meta = {
            "pid": target.pid,
            "starttime": after.starttime,
            "process_ticks": after.process_ticks,
            "boot_id": snapshot.boot_id,
            "command_duration_sec": command_duration_sec,
            "device_uptime_ns": snapshot.uptime_midpoint_ns,
            "total_ticks_twice": snapshot.total_twice,
            "counter_uncertainty_ticks": snapshot.total_span,
        }
        if "android_cpu_usage" in ids:
            cpu_error = self._snapshot_cpu_error(snapshot)
            if cpu_error == "permission":
                await self._cpu_gap(cpu_error, unreadable=True)
            elif cpu_error is not None:
                await self._cpu_gap(cpu_error)
            else:
                previous = self._cpu_previous
                if previous is None:
                    self._cpu_previous = snapshot
                else:
                    previous_at = previous.uptime_midpoint_ns
                    current_at = snapshot.uptime_midpoint_ns
                    if previous.boot_id != snapshot.boot_id:
                        await self._cpu_gap("device_rebooted", baseline=snapshot)
                    elif previous.process_after.starttime != after.starttime:
                        await self._cpu_gap("process_identity_changed", baseline=snapshot)
                    elif current_at <= previous_at:
                        await self._cpu_gap("cpu_uptime_not_increasing", baseline=snapshot)
                    elif current_at - previous_at > max(
                        5_000_000_000,
                        self.plan.intervals_ms.get("cpu", 1000) * 3_000_000,
                    ):
                        await self._cpu_gap("cpu_window_stale", baseline=snapshot)
                    else:
                        total_delta_twice = snapshot.total_twice - previous.total_twice
                        process_delta = after.process_ticks - previous.process_after.process_ticks
                        if total_delta_twice <= 0:
                            await self._cpu_gap("cpu_counter_reset", baseline=snapshot)
                        elif (previous.total_span + snapshot.total_span) * 100 > total_delta_twice * 5:
                            await self._cpu_gap("cpu_counter_uncertainty", baseline=snapshot)
                        elif process_delta < 0 or process_delta * 2 > total_delta_twice:
                            await self._cpu_gap("invalid_cpu_window", baseline=snapshot)
                        else:
                            self._cpu_previous = snapshot
                            await self._sample(
                                "android_cpu_usage",
                                200.0 * process_delta / total_delta_twice,
                                at,
                                current_at - previous_at,
                                **meta,
                            )
        if snapshot.rss_kib is not None:
            await self._sample(
                "android_rss_mib",
                snapshot.rss_kib / 1024,
                at,
                int(command_duration_sec * 1_000_000_000),
                **meta,
            )
        elif "android_rss_mib" in ids:
            await self._state(["android_rss_mib"], "gap", "暂未读取到应用内存数据")

    async def _pss(self):
        if not await self._process_ready({"android_pss_mib"}):
            return
        target = self._target
        start = time.monotonic_ns()
        before = parse_process_stat(await self._read(["cat", f"/proc/{target.pid}/stat"]))
        text = await self._read(["dumpsys", "meminfo", "--local", "-s", str(target.pid)], timeout=4)
        after = parse_process_stat(await self._read(["cat", f"/proc/{target.pid}/stat"]))
        ended = time.monotonic_ns()
        at = (start + ended) // 2
        if before.starttime != after.starttime or (target.starttime is not None and before.starttime != target.starttime):
            raise ValueError("Process identity changed")
        value = parse_pss_kib(text)
        if value is None:
            await self._state(["android_pss_mib"], "gap", "系统未提供应用的 PSS 内存数据")
            return
        await self._sample(
            "android_pss_mib",
            value / 1024,
            at,
            ended - start,
            breakdown_mib=parse_memory_breakdown(text),
            pid=target.pid,
            starttime=target.starttime,
            command_duration_sec=(ended - start) / 1e9,
        )

    async def _network(self):
        if time.monotonic() < self._network_retry_at:
            return
        if self.validate_identity:
            await self.validate_identity()
        boot = (await self._read(["cat", "/proc/sys/kernel/random/boot_id"])).strip()
        if not boot:
            raise RuntimeError("Unable to verify device boot identity")
        if self._boot_id is not None and self._boot_id != boot:
            self._network_previous = None
            self._advance_epoch(self._ids)
            await self._state(self._ids, "gap", "device_rebooted")
        self._boot_id = boot
        ids = self._ids & {
            "android_uid_rx_kibps",
            "android_uid_tx_kibps",
            "android_uid_total_kibps",
        }
        definition_source = next(d.source for d in self.plan.definitions if d.metric_id in ids)
        preferred = self._network_source or definition_source
        candidates = sorted(NETWORK_COMMANDS, key=lambda name: name != preferred)
        source = None
        totals = None
        problems = {}
        start = time.monotonic_ns()
        for candidate in candidates:
            candidate_started = time.monotonic_ns()
            try:
                totals = parse_uid_totals(await self._read(NETWORK_COMMANDS[candidate]), self.plan.app.uid)
            except (RuntimeError, ValueError, OSError) as exc:
                if any(s in str(exc).lower() for s in (
                    "device offline", "no devices", "device not found", "disconnected", "采集目标身份已改变",
                )):
                    raise
                problems[candidate] = str(exc)[:160]
                continue
            if totals is not None:
                source = candidate
                start = candidate_started
                break
            problems[candidate] = "未找到目标 UID 的有效实时计数"
        ended = time.monotonic_ns()
        at = (start + ended) // 2
        if totals is None:
            if self._network_previous is not None:
                self._advance_epoch(ids)
            self._network_previous = None
            self._network_source = None
            self._network_retry_at = time.monotonic() + 5
            await self._state(ids, "gap", "暂未读取到当前应用的有效网络计数，将继续重试", sources=problems, next_retry_sec=5)
            return
        if self._network_source is not None and self._network_source != source:
            self._network_previous = None
            self._advance_epoch(ids)
            await self._state(ids, "gap", "网络数据源已切换，正在重新建立采样基线", source=source)
        self._network_source = source
        previous = self._network_previous
        self._network_previous = (totals, at)
        if previous is None:
            return
        elapsed = (at - previous[1]) / 1e9
        rates = uid_rate_kibps(previous[0], totals, elapsed)
        if rates is None or elapsed > max(10, self.plan.intervals_ms.get("network", 2000) / 1000 * 3):
            await self._state(ids, "gap", "uid_counter_reset_or_stale")
            return
        for direction, value in zip(("rx", "tx", "total"), (*rates, sum(rates))):
            await self._sample(
                f"android_uid_{direction}_kibps",
                value,
                at,
                at - previous[1],
                uid=self.plan.app.uid,
                user_id=self.plan.app.user_id,
                source=source,
                rx_bytes=totals[0],
                tx_bytes=totals[1],
                command_duration_sec=(ended - start) / 1e9,
            )

    async def _screen_fps(self):
        metric_id = "android_screen_fps"
        failures = 0
        while not self._stopped and not self._closing.is_set():
            await self._state([metric_id], "starting", "正在准备屏幕帧率采集")
            source = self._screen_source = ScreenFrameSource(self.adb, self.serial)
            try:
                async for sample in source.samples():
                    await self._sample(
                        metric_id,
                        sample.value,
                        sample.at_monotonic_ns,
                        sample.window_ns,
                        end_boottime_ns=sample.end_boottime_ns,
                        clock_alignment="device_boottime",
                        clock_uncertainty_ms=sample.clock_uncertainty_ns / 1_000_000,
                        delivery_delay_sec=max(0, time.monotonic_ns() - sample.at_monotonic_ns) / 1e9,
                        tail_window=sample.window_ns < 1_000_000_000,
                        window_revision=sample.revision,
                    )
                    failures = 0
                return
            except (ScreenFrameUnavailableError, ScreenFrameCleanupError) as exc:
                await self._disable([metric_id], str(exc))
                return
            except (RuntimeError, OSError, ValueError) as exc:
                # samples() has closed the failed trace before propagating the
                # error. Keep its uncertain windows as gaps and start afresh.
                self._advance_epoch({metric_id})
                failures += 1
                delay = self.RETRY_DELAYS[min(failures - 1, len(self.RETRY_DELAYS) - 1)]
                await self._state(
                    [metric_id], "gap",
                    "帧率采集已中断" if self._stopped else "帧率数据暂不可用，正在重新采集",
                    detail=str(exc), retry_count=failures,
                    next_retry_sec=None if self._stopped else delay,
                    **getattr(exc, "metadata", {}),
                )
            finally:
                self._screen_source = None
            await self._wait_for_retry(delay)

    async def events(self):
        if self._started:
            raise RuntimeError("Collector already started")
        self._started = True
        active_ids = self._ids - self.plan.unavailable_metrics.keys()
        for metric_id, reason in self.plan.unavailable_metrics.items():
            await self._state([metric_id], "unsupported", reason)
        groups = [
            (
                active_ids & {"android_cpu_usage", "android_rss_mib"},
                self.plan.intervals_ms.get("cpu", 1000) / 1000,
                self._proc,
            ),
            (
                active_ids & {"android_pss_mib"},
                self.plan.intervals_ms.get("pss", 5000) / 1000,
                self._pss,
            ),
            (
                active_ids
                & {
                    "android_uid_rx_kibps",
                    "android_uid_tx_kibps",
                    "android_uid_total_kibps",
                },
                self.plan.intervals_ms.get("network", 2000) / 1000,
                self._network,
            ),
        ]
        # Preserve app/user identity checks even without the network sampler.
        app_ids = active_ids - {"android_screen_fps"}
        if self.validate_identity and app_ids:
            groups.append((app_ids, 2.0, self.validate_identity))
        self._tasks = [
            asyncio.create_task(self._periodic(ids, interval, fn, emit_starting=fn != self.validate_identity))
            for ids, interval, fn in groups
            if ids
        ]
        if "android_screen_fps" in active_ids:
            self._screen_task = asyncio.create_task(self._screen_fps())
            self._tasks.append(self._screen_task)
        for task in self._tasks:
            task.add_done_callback(self._sampler_finished)
        try:
            while True:
                if self._fatal is not None and not self._stopped:
                    await self.stop()
                if not self._queue.empty():
                    yield self._queue.get_nowait()
                    continue
                if self._closing.is_set():
                    for event in self._terminal:
                        yield event
                    if self._fatal is not None:
                        raise self._fatal
                    break
                read = asyncio.create_task(self._queue.get())
                close = asyncio.create_task(self._closing.wait())
                try:
                    await asyncio.wait([read, close], return_when=asyncio.FIRST_COMPLETED)
                    if read.done():
                        yield read.result()
                finally:
                    for task in (read, close):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(read, close, return_exceptions=True)
        finally:
            await self.stop()

    def _sampler_finished(self, task):
        if not task.cancelled() and task.exception() is not None:
            self._fatal = self._fatal or task.exception()
            self._closing.set()

    async def stop(self):
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._shutdown())
        await asyncio.shield(self._stop_task)

    async def _shutdown(self):
        self._stopped = True
        source = self._screen_source
        # Stop application samplers first; let Perfetto flush already-presented
        # screen frames before its reader is cancelled.
        for task in self._tasks:
            if task is not self._screen_task:
                task.cancel()
        if source is not None:
            try:
                await asyncio.wait_for(source.stop(), 3.5)
                if self._screen_task is not None:
                    await asyncio.wait_for(asyncio.shield(self._screen_task), 0.5)
            except (TimeoutError, RuntimeError, OSError):
                pass
        for task in self._tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if source is not None:
            # Cancelling the reader cannot cancel its shielded source cleanup.
            # Join that cleanup before reporting the collector as stopped.
            try:
                await asyncio.wait_for(source.close(), 4)
            except (TimeoutError, RuntimeError, OSError, ValueError) as exc:
                await self._state(["android_screen_fps"], "gap", "帧率采集清理未能确认完成", detail=str(exc))
        await self._state(self._ids, "stopped")
        self._closing.set()
