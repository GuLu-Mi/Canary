import asyncio
import sys
import pytest


def test_package_validation():
    from canary.adapters.adb import validate_package

    assert validate_package("com.example.app") == "com.example.app"
    for bad in ["x;reboot", "a b", "$(id)", "a\n"]:
        with pytest.raises(ValueError):
            validate_package(bad)


def test_shell_quotes_remote_argument_and_native_serial():
    from canary.adapters.adb import AdbClient, CompletedAdbCommand

    class Client(AdbClient):
        async def run(self, serial, args, **kw):
            self.called = (serial, args)
            return CompletedAdbCommand("", "", 0, 0)

    c = Client(sys.executable)
    asyncio.run(
        c.shell(
            "host:5555",
            ["dumpsys", "SurfaceFlinger", "--latency", "a $x ('b')"],
            timeout_sec=1,
            max_bytes=100,
        )
    )
    import shlex

    assert c.called[0] == "host:5555"
    assert shlex.split(c.called[1][1]) == [
        "dumpsys",
        "SurfaceFlinger",
        "--latency",
        "a $x ('b')",
    ]


def test_subprocess_timeout_and_output_bound():
    from canary.adapters.adb import AdbClient, AdbTimeoutError, AdbOutputLimitError

    c = AdbClient(sys.executable)

    async def check():
        with pytest.raises(AdbTimeoutError):
            await c.run(
                None,
                ["-c", "import time; time.sleep(10)"],
                timeout_sec=0.03,
                max_bytes=100,
            )
        with pytest.raises(AdbOutputLimitError):
            await c.run(None, ["-c", 'print("x"*10000)'], timeout_sec=1, max_bytes=100)
        result = await c.run(None, ["-c", 'print("ok")'], timeout_sec=1, max_bytes=100)
        assert result.stdout == "ok\n" and result.returncode == 0

    asyncio.run(check())
