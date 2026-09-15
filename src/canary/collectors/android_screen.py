"""Session-owned Perfetto transport; no application, window or layer selection."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import shlex
import time
import uuid

from ..adapters.adb import checked

FRAME_SOURCE = "android.surfaceflinger.frametimeline"


class ScreenFrameUnavailableError(RuntimeError):
    """The required collection capability is absent."""


class ScreenFrameCleanupError(RuntimeError):
    """A replacement trace must not start while prior ownership is uncertain."""


TRACE_CONFIG = f"""buffers {{ size_kb: 4096 fill_policy: RING_BUFFER }}
data_sources {{ config {{ name: "{FRAME_SOURCE}" }} }}
builtin_data_sources {{ snapshot_interval_ms: 1000 }}
write_into_file: true
file_write_period_ms: 1000
flush_period_ms: 1000
"""


@dataclass(frozen=True)
class ScreenSample:
    value: float
    at_monotonic_ns: int
    window_ns: int
    end_boottime_ns: int
    clock_uncertainty_ns: int
    revision: int = 0


class ScreenFrameSource:
    READ_TIMEOUT = 8.0
    STDERR_LIMIT = 8192
    STOP_ATTACH_TIMEOUT = 2.0
    PROCESS_EXIT_TIMEOUT = 1.0
    PIPE_DRAIN_TIMEOUT = 0.25

    def __init__(self, adb, serial):
        self.adb, self.serial = adb, serial
        self.key = "canary-screen-" + uuid.uuid4().hex
        self._process = None
        self._stderr_task = None
        self._stderr = bytearray()
        self._stop_task = None
        self._close_task = None
        self._stdout_lock = asyncio.Lock()
        self._stdout_read_task = None
        self._discard_task = None
        self._reading_samples = False
        self._aborted = False
        self.stopping = False
        self._clock_offset = None
        self.clock_uncertainty_ns = 0

    async def synchronize_clock(self):
        # /proc/uptime and FrameTimeline both use BOOTTIME. Pick the smallest
        # round trip, allowing for uptime's centisecond precision. Never use
        # phone/desktop wall clocks, or assume BOOTTIME equals MONOTONIC.
        candidates = []
        for _ in range(3):
            before = time.monotonic_ns()
            output = checked(await self.adb.shell(self.serial, ["cat", "/proc/uptime"]))
            after = time.monotonic_ns()
            try:
                uptime = Decimal(output.split()[0])
                if not uptime.is_finite() or uptime < 0:
                    raise ValueError
                device_ns = int(uptime * 1_000_000_000)
            except (InvalidOperation, IndexError, ValueError):
                raise RuntimeError("无法读取设备时间，屏幕帧率暂不可用") from None
            candidates.append((after - before, (before + after) // 2 - device_ns))
        uncertainty, self._clock_offset = min(candidates)
        self.clock_uncertainty_ns = uncertainty // 2 + 10_000_000
        if uncertainty > 500_000_000:
            raise RuntimeError("设备时间同步延迟过大，无法准确对齐屏幕帧率")

    def to_host_time(self, boottime_ns):
        if self._clock_offset is None:
            raise RuntimeError("屏幕帧率时钟尚未同步")
        return boottime_ns + self._clock_offset

    def command(self):
        if not self.adb.path:
            raise ScreenFrameUnavailableError("未找到 ADB，无法采集屏幕帧率")
        # traced cannot inherit adbd's output socket on production Android.
        # A native pipe is accepted and keeps the trace off device storage.
        # Detach uses a private key so cleanup never targets another trace.
        return [self.adb.path, "-s", self.serial, "shell", "-T", f"perfetto --txt -c - -o - --detach={shlex.quote(self.key)} | cat"]

    @property
    def stderr_text(self):
        return self._stderr.decode("utf-8", "replace")

    async def _drain_stderr(self):
        while chunk := await self._process.stderr.read(4096):
            self._stderr.extend(chunk)
            if len(self._stderr) > self.STDERR_LIMIT:
                del self._stderr[: -self.STDERR_LIMIT]

    async def start(self):
        if self.stopping:
            return
        self._process = await asyncio.create_subprocess_exec(
            *self.command(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        if self.stopping:
            # stop() may have completed while process creation was pending.
            # Never send a config (or detach a remote trace) after that point.
            self._process.stdin.close()
            await self._terminate_process()
            return
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        self._process.stdin.write((TRACE_CONFIG + f'unique_session_name: "{self.key}"\n').encode())
        try:
            await self._process.stdin.drain()
        finally:
            self._process.stdin.close()

    async def read_chunk(self):
        async with self._stdout_lock:
            if self._aborted:
                raise RuntimeError("屏幕帧数据未完成最终读取，已中止采集")
            self._stdout_read_task = asyncio.create_task(self._process.stdout.read(65536))
            try:
                chunk = await asyncio.wait_for(self._stdout_read_task, self.READ_TIMEOUT)
            except TimeoutError:
                raise RuntimeError("屏幕帧数据读取超时，请检查 USB 连接；其他指标继续采集") from None
            except asyncio.CancelledError:
                if self._aborted:
                    raise RuntimeError("屏幕帧数据未完成最终读取，已中止采集") from None
                raise
            finally:
                self._stdout_read_task = None
            if self._aborted:
                raise RuntimeError("屏幕帧数据未完成最终读取，已中止采集")
            return chunk

    async def samples(self):
        from .android_frametimeline import FrameTimelineDecoder

        try:
            available = checked(await self.adb.shell(self.serial, ["perfetto", "--query"], timeout_sec=5))
            if FRAME_SOURCE not in available:
                raise ScreenFrameUnavailableError("当前系统未提供屏幕帧率数据，需要 Android 12 或更新版本并支持 FrameTimeline")
            await self.synchronize_clock()
            if self.stopping:
                return
            decoder = FrameTimelineDecoder()
            await self.start()
            if self.stopping and self._process.returncode is not None:
                return
            self._reading_samples = True
            while chunk := await self.read_chunk():
                for window in decoder.feed(chunk):
                    yield self._sample(window)
            if not self.stopping:
                raise RuntimeError("屏幕帧数据流已停止，其他指标继续采集" + (f"：{self.stderr_text[-240:]}" if self.stderr_text else ""))
            for window in decoder.finish():
                yield self._sample(window)
        finally:
            self._reading_samples = False
            try:
                await self.close()
            except (RuntimeError, OSError, ValueError) as exc:
                raise ScreenFrameCleanupError(str(exc)) from exc

    def _sample(self, window):
        at = self.to_host_time(window.end_boottime_ns)
        if at > time.monotonic_ns() + self.clock_uncertainty_ns:
            raise RuntimeError("设备时间发生变化，无法准确对齐屏幕帧率")
        return ScreenSample(window.value, at, window.window_ns, window.end_boottime_ns, self.clock_uncertainty_ns, window.revision)

    async def _stop_trace(self):
        # --attach/--stop addresses our opaque consumer key, not a global trace.
        # A just-started consumer may not have completed Detach yet. Only the
        # documented "not detached" exit code is retryable, within one budget.
        deadline = time.monotonic() + self.STOP_ATTACH_TIMEOUT
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                async with asyncio.timeout(remaining):
                    result = await self.adb.shell(
                        self.serial,
                        ["perfetto", f"--attach={self.key}", "--stop"],
                        timeout_sec=remaining,
                        max_bytes=16384,
                    )
            except TimeoutError:
                break
            if result.returncode != 2:
                checked(result)
                return
            await asyncio.sleep(min(0.05, max(0, deadline - time.monotonic())))
        raise RuntimeError("等待屏幕帧率会话 attach 就绪超时，无法确认远端采集已停止")

    async def _discard_stdout(self):
        async with self._stdout_lock:
            while await self._process.stdout.read(65536):
                pass

    def _ensure_discard(self):
        if self._process is not None and (self._discard_task is None or self._discard_task.cancelled()):
            self._discard_task = asyncio.create_task(self._discard_stdout())

    async def _terminate_process(self):
        self._aborted = True
        if self._stdout_read_task is not None:
            self._stdout_read_task.cancel()
        self._ensure_discard()
        if self._stderr_task is None:
            self._stderr_task = asyncio.create_task(self._drain_stderr())
        if self._process.returncode is None:
            try:
                self._process.kill()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(
                asyncio.gather(self._process.wait(), self._discard_task, self._stderr_task, return_exceptions=True),
                self.PIPE_DRAIN_TIMEOUT,
            )
        except TimeoutError:
            # asyncio's high-level Process has no close-pipes API. Closing its
            # subprocess transport releases paused pipes, including inherited
            # descriptors whose EOF may never arrive after killing the parent.
            self._process._transport.close()
            try:
                await asyncio.wait_for(self._process.wait(), self.PIPE_DRAIN_TIMEOUT)
            except TimeoutError:
                raise RuntimeError("无法在限定时间内确认 ADB 屏幕采集进程已退出") from None

    async def _stop(self):
        self.stopping = True
        if self._process is None:
            return
        if not self._reading_samples:
            self._ensure_discard()
        error = None
        try:
            await self._stop_trace()
        except (RuntimeError, OSError, ValueError) as exc:
            error = exc
        try:
            await asyncio.wait_for(self._process.wait(), self.PROCESS_EXIT_TIMEOUT)
        except TimeoutError:
            await self._terminate_process()
        if error is not None:
            raise RuntimeError("无法确认远端屏幕帧率采集已停止：" + str(error)) from error

    async def stop(self):
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._stop())
        await asyncio.shield(self._stop_task)

    async def close(self):
        if self._close_task is None:
            self._close_task = asyncio.create_task(self._close())
        await asyncio.shield(self._close_task)

    async def _close(self):
        if not self._reading_samples:
            self._ensure_discard()
        try:
            await self.stop()
        finally:
            if self._discard_task is not None and not self._discard_task.done():
                try:
                    await asyncio.wait_for(asyncio.shield(self._discard_task), self.PIPE_DRAIN_TIMEOUT)
                except TimeoutError:
                    self._process._transport.close()
            tasks = [task for task in (self._discard_task, self._stderr_task) if task is not None]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
