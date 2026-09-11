import asyncio
import sys
from types import SimpleNamespace

import pytest

from canary.adapters.adb import CompletedAdbCommand


@pytest.mark.asyncio
async def test_clock_anchor_uses_uptime_boottime_not_wall_clock(monkeypatch):
    from canary.collectors.android_screen import ScreenFrameSource

    ticks = iter([1_000_000_000, 1_020_000_000, 2_000_000_000, 2_004_000_000, 3_000_000_000, 3_010_000_000])
    monkeypatch.setattr("canary.collectors.android_screen.time.monotonic_ns", lambda: next(ticks))

    class Adb:
        path = "adb"
        calls = 0

        async def shell(self, serial, args, **kw):
            assert args == ["cat", "/proc/uptime"]
            self.calls += 1
            return CompletedAdbCommand(f"{100 + self.calls}.00 200.0", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    await source.synchronize_clock()
    assert source.to_host_time(102_000_000_000) == 2_002_000_000
    assert source.to_host_time(103_000_000_000) == 3_002_000_000


@pytest.mark.asyncio
async def test_source_streams_bytes_and_stops_only_its_own_trace(tmp_path):
    from canary.collectors.android_screen import ScreenFrameSource

    source_ref = []

    class Adb:
        path = sys.executable
        stopped = []

        async def shell(self, serial, args, **kw):
            self.stopped.append(args)
            assert args[0] == "perfetto" and args[1] == f"--attach={source_ref[0].key}" and args[2] == "--stop"
            source_ref[0]._process.terminate()
            return CompletedAdbCommand("", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    source_ref.append(source)
    # A real subprocess verifies bounded stderr draining and process cleanup.
    source.command = lambda: [
        sys.executable,
        "-c",
        "import sys,time; sys.stdin.buffer.read(); sys.stderr.write('x'*200000); sys.stderr.flush(); sys.stdout.buffer.write(b'trace'); sys.stdout.flush(); time.sleep(60)",
    ]
    try:
        await source.start()
        assert await source.read_chunk() == b"trace"
        await asyncio.gather(source.stop(), source.stop())
        assert source._process.returncode is not None
        assert len(source.stderr_text) <= source.STDERR_LIMIT
        assert len(source.adb.stopped) == 1
    finally:
        await source.close()


@pytest.mark.asyncio
async def test_stream_read_timeout_is_data_unavailable_not_zero():
    from canary.collectors.android_screen import ScreenFrameSource

    source = ScreenFrameSource(SimpleNamespace(path=sys.executable), "serial")
    source.command = lambda: [sys.executable, "-c", "import time; time.sleep(60)"]
    source.READ_TIMEOUT = 0.02

    # No real remote command exists in this fixture.
    async def stop_trace():
        if source._process.returncode is None:
            source._process.terminate()

    source._stop_trace = stop_trace
    try:
        await source.start()
        with pytest.raises(RuntimeError, match="超时"):
            await source.read_chunk()
    finally:
        await source.close()
    assert source._process.returncode is not None


@pytest.mark.asyncio
async def test_stop_during_process_creation_cannot_leave_a_late_started_trace(monkeypatch):
    from canary.collectors.android_screen import ScreenFrameSource

    source = ScreenFrameSource(SimpleNamespace(path=sys.executable), "serial")
    source.command = lambda: [sys.executable, "-c", "import time; time.sleep(60)"]
    spawned = asyncio.Event()
    release = asyncio.Event()
    create = asyncio.create_subprocess_exec

    async def delayed_create(*args, **kwargs):
        spawned.set()
        await release.wait()
        return await create(*args, **kwargs)

    monkeypatch.setattr("canary.collectors.android_screen.asyncio.create_subprocess_exec", delayed_create)
    starting = asyncio.create_task(source.start())
    try:
        await spawned.wait()
        await source.stop()
        release.set()
        await starting
        assert source._process.returncode is not None
    finally:
        release.set()
        await starting
        if source._process and source._process.returncode is None:
            source._process.kill()
            await source._process.wait()
        await source.close()


@pytest.mark.asyncio
async def test_close_drains_full_stdout_after_the_decoder_stops_reading():
    from canary.collectors.android_screen import ScreenFrameSource

    class Adb:
        path = sys.executable

        async def shell(self, *args, **kwargs):
            return CompletedAdbCommand("", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    source.command = lambda: [
        sys.executable, "-c",
        "import sys,time;sys.stdin.buffer.read();sys.stdout.buffer.write(b'x'*1000000);sys.stdout.flush();time.sleep(60)",
    ]
    try:
        await source.start()
        async with asyncio.timeout(2):
            while len(source._process.stdout._buffer) < 131072:
                await asyncio.sleep(0.005)
        async with asyncio.timeout(2):
            await source.close()
        assert source._process.returncode is not None
        assert source._stop_task.done()
    finally:
        if source._process is not None:
            if source._process.returncode is None:
                source._process.kill()
            # Also make the failing regression safe to run against the old code:
            # a paused StreamReader otherwise keeps Process.wait() pending.
            source._process._transport.close()
            await asyncio.wait_for(source._process.wait(), 1)
        await source.close()


@pytest.mark.asyncio
async def test_attach_stop_retries_until_the_private_session_has_detached():
    from canary.collectors.android_screen import ScreenFrameSource

    stopped = asyncio.Event()

    class Adb:
        path = "unused-adb"
        attempts = 0

        async def shell(self, serial, args, **kwargs):
            assert args == ["perfetto", f"--attach={source.key}", "--stop"]
            self.attempts += 1
            if self.attempts == 1:
                return CompletedAdbCommand("", "Session re-attach failed", 2, 0)
            stopped.set()
            return CompletedAdbCommand("", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    await source._stop_trace()
    assert stopped.is_set()


@pytest.mark.asyncio
async def test_cancelling_close_does_not_cancel_pipe_cleanup():
    from canary.collectors.android_screen import ScreenFrameSource

    stopping = asyncio.Event()

    class Adb:
        path = sys.executable

        async def shell(self, *args, **kwargs):
            stopping.set()
            await asyncio.sleep(0.05)
            return CompletedAdbCommand("", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    source.command = lambda: [sys.executable, "-c", "import sys,time;sys.stdin.buffer.read();sys.stdout.buffer.write(b'x'*1000000);sys.stdout.flush();time.sleep(60)"]
    try:
        await source.start()
        closing = asyncio.create_task(source.close())
        await stopping.wait()
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing
        async with asyncio.timeout(2):
            await source.close()
        assert source._process.returncode is not None
        assert not source._stop_task.cancelled()
        assert source._discard_task.done() and source._stderr_task.done()
    finally:
        if source._process is not None:
            if source._process.returncode is None:
                source._process.kill()
            source._process._transport.close()
            await asyncio.wait_for(source._process.wait(), 1)


@pytest.mark.asyncio
async def test_attach_stop_failure_is_not_reported_as_success():
    from canary.collectors.android_screen import ScreenFrameSource

    class Adb:
        path = "unused-adb"

        async def shell(self, *args, **kwargs):
            return CompletedAdbCommand("", "permission denied", 1, 0)

    source = ScreenFrameSource(Adb(), "serial")
    with pytest.raises(RuntimeError, match="permission denied"):
        await source._stop_trace()


@pytest.mark.asyncio
async def test_attach_readiness_retry_has_a_total_deadline():
    from canary.collectors.android_screen import ScreenFrameSource

    class Adb:
        path = "unused-adb"

        async def shell(self, *args, **kwargs):
            return CompletedAdbCommand("", "Session re-attach failed", 2, 0)

    source = ScreenFrameSource(Adb(), "serial")
    source.STOP_ATTACH_TIMEOUT = 0.03
    async with asyncio.timeout(0.2):
        with pytest.raises(RuntimeError, match="停止|attach"):
            await source._stop_trace()


@pytest.mark.asyncio
async def test_normal_stop_leaves_final_stdout_for_the_sample_decoder(tmp_path):
    import time
    from canary.collectors.android_screen import ScreenFrameSource
    from test_android_frametimeline import ORIGIN, SECOND, service, start, end, close

    stop_file = tmp_path / "stop"
    prefix = service(1, ORIGIN) + start(1, ORIGIN) + end(1, ORIGIN + SECOND // 2) + service(4, ORIGIN + 3 * SECOND)
    tail = start(2, ORIGIN + SECOND) + end(2, ORIGIN + SECOND * 3 // 2) + close(ORIGIN + 4 * SECOND)

    class Adb:
        path = sys.executable

        async def shell(self, serial, args, **kwargs):
            if args == ["perfetto", "--query"]:
                return CompletedAdbCommand("android.surfaceflinger.frametimeline", "", 0, 0)
            assert args == ["perfetto", f"--attach={source.key}", "--stop"]
            stop_file.write_text("stop")
            return CompletedAdbCommand("", "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")

    async def synchronized():
        source._clock_offset = time.monotonic_ns() - ORIGIN - 5 * SECOND

    source.synchronize_clock = synchronized
    source.command = lambda: [
        sys.executable, "-c",
        "import sys,time,pathlib;sys.stdin.buffer.read();"
        f"sys.stdout.buffer.write(bytes.fromhex('{prefix.hex()}'));sys.stdout.flush();"
        f"stop=pathlib.Path({str(stop_file)!r})\n"
        "while not stop.exists(): time.sleep(.005)\n"
        f"sys.stdout.buffer.write(bytes.fromhex('{tail.hex()}'));sys.stdout.flush()",
    ]
    samples = []
    try:
        async with asyncio.timeout(3):
            async for sample in source.samples():
                samples.append(sample)
                if len(samples) == 1:
                    await source.stop()
        assert [sample.value for sample in samples] == [1, 1, 0, 0]
        assert source._process.returncode == 0
    finally:
        stop_file.touch()
        await source.close()


@pytest.mark.asyncio
async def test_decoder_error_with_large_stdout_preserves_error_and_cleans_process():
    from canary.collectors.android_frametimeline import FrameTimelineError
    from canary.collectors.android_screen import ScreenFrameSource

    class Adb:
        path = sys.executable

        async def shell(self, serial, args, **kwargs):
            if args == ["perfetto", "--query"]:
                text = "android.surfaceflinger.frametimeline"
            elif args == ["cat", "/proc/uptime"]:
                text = "100.00 100.00"
            else:
                assert args == ["perfetto", f"--attach={source.key}", "--stop"]
                text = ""
            return CompletedAdbCommand(text, "", 0, 0)

    source = ScreenFrameSource(Adb(), "serial")
    source.command = lambda: [sys.executable, "-c", "import sys,time;sys.stdin.buffer.read();sys.stdout.buffer.write(b'\\x00'*1000000);sys.stdout.flush();time.sleep(60)"]
    try:
        async with asyncio.timeout(2):
            with pytest.raises(FrameTimelineError, match="packet"):
                async for _ in source.samples():
                    pytest.fail("Malformed frame data must not produce a sample")
        assert source._process.returncode is not None
        assert source._discard_task.done() and source._stderr_task.done()
    finally:
        if source._process is not None:
            if source._process.returncode is None:
                source._process.kill()
            source._process._transport.close()
            await asyncio.wait_for(source._process.wait(), 1)
        await source.close()
