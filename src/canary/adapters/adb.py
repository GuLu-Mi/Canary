"""Bounded local ADB subprocesses with explicit device selection and shell quoting."""

from __future__ import annotations
import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shlex
import shutil
import time


class AdbTimeoutError(RuntimeError):
    pass


class AdbOutputLimitError(RuntimeError):
    pass


class AdbCommandError(RuntimeError):
    pass


@dataclass(frozen=True)
class CompletedAdbCommand:
    stdout: str
    stderr: str
    returncode: int
    duration_sec: float


def validate_package(package: str) -> str:
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)+", package):
        raise ValueError("Invalid Android application ID")
    return package


def discover_tool(name: str, configured: str | None = None) -> str | None:
    if configured:
        return (
            configured
            if Path(configured).is_file() and os.access(configured, os.X_OK)
            else None
        )
    path = shutil.which(name)
    if path:
        return path
    roots = [
        os.getenv("ANDROID_SDK_ROOT"),
        os.getenv("ANDROID_HOME"),
        str(Path.home() / "Library/Android/sdk"),
    ]
    for root in roots:
        if not root:
            continue
        candidates = (
            [Path(root) / "platform-tools" / name]
            if name == "adb"
            else sorted((Path(root) / "build-tools").glob("*/aapt2"), reverse=True)
        )
        for candidate in candidates:
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return str(candidate)
    return None


class AdbClient:
    def __init__(self, path: str | None = None):
        self.path = path or discover_tool("adb")
        self._limits: dict[str, asyncio.Semaphore] = {}

    async def run(
        self,
        serial: str | None,
        args: list[str],
        *,
        timeout_sec: float = 5,
        max_bytes: int = 2_000_000,
    ) -> CompletedAdbCommand:
        if not self.path:
            raise FileNotFoundError("ADB is not installed")
        if timeout_sec <= 0 or max_bytes <= 0:
            raise ValueError("Positive command limits required")
        sem = self._limits.setdefault(serial or "", asyncio.Semaphore(2))
        async with sem:
            command = (
                [self.path] + (["-s", serial] if serial is not None else []) + args
            )
            started = time.monotonic()
            process = await asyncio.create_subprocess_exec(
                *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
            )
            size = 0

            async def read(stream):
                nonlocal size
                chunks = []
                while chunk := await stream.read(65536):
                    size += len(chunk)
                    if size > max_bytes:
                        raise AdbOutputLimitError("ADB output limit exceeded")
                    chunks.append(chunk)
                return b"".join(chunks).decode("utf-8", "replace")

            tasks = [
                asyncio.create_task(read(process.stdout)),
                asyncio.create_task(read(process.stderr)),
            ]
            try:
                async with asyncio.timeout(timeout_sec):
                    stdout, stderr = await asyncio.gather(*tasks)
                    await process.wait()
                return CompletedAdbCommand(
                    stdout, stderr, process.returncode, time.monotonic() - started
                )
            except BaseException as exc:
                if process.returncode is None:
                    process.kill()
                await process.wait()
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                if isinstance(exc, TimeoutError):
                    raise AdbTimeoutError("ADB command timed out") from exc
                raise

    async def shell(
        self,
        serial: str,
        args: list[str],
        *,
        timeout_sec: float = 5,
        max_bytes: int = 2_000_000,
    ) -> CompletedAdbCommand:
        return await self.run(
            serial,
            ["shell", shlex.join(args)],
            timeout_sec=timeout_sec,
            max_bytes=max_bytes,
        )


def checked(result: CompletedAdbCommand) -> str:
    text = result.stdout + "\n" + result.stderr
    if result.returncode or any(
        x in text.lower()
        for x in (
            "permission denied",
            "not permitted",
            "unauthorized",
            "device offline",
            "can't find service",
        )
    ):
        raise AdbCommandError(text.strip()[:500])
    return result.stdout
