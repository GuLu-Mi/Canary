"""Test-only Android collection fixture; never constructs an ADB client."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import time
from typing import AsyncIterator

from canary.adapters.android import AndroidProvider, android_definitions
from canary.metric_catalog import device_id_for
from canary.collectors.clock import CollectionClock
from canary.schemas import (
    AppInfo,
    AppListResponse,
    AppMetadataResponse,
    CapabilityResponse,
    CapturePlan,
    CollectionEvent,
    CollectionSample,
    CollectionStateEvent,
    DeviceInfo,
    MetricCapability,
    ProcessTarget,
    ProviderStatus,
)


class FakeAndroidProvider(AndroidProvider):
    def __init__(self, settings):
        self.settings = settings
        device = DeviceInfo(
            device_id=device_id_for("android", "canary-test-android"),
            platform="android",
            name="Test Android",
            model="Test device",
            os_version="16",
            api_level=36,
            connection_type="test_fixture",
            state="ready",
            raw={"test_fixture": True, "user_id": 0},
        )
        self._devices = {device.device_id: device}
        self._app = AppInfo(
            app_id="com.example.canary",
            name="Canary Test App",
            name_source="system",
            version="1",
            user_id=0,
            uid=10001,
        )
        self._target = ProcessTarget(
            pid=1234,
            starttime=1,
            uid=10001,
            process_name=self._app.app_id,
            is_main=True,
        )

    async def status(self) -> ProviderStatus:
        return ProviderStatus(
            platform="android",
            state="ready",
            message="Synthetic Android test; no phone connection",
        )

    async def discover(self) -> list[DeviceInfo]:
        return list(self._devices.values())

    async def list_devices(self) -> list[DeviceInfo]:
        return await self.discover()

    async def list_apps(self, device: DeviceInfo) -> AppListResponse:
        if device.device_id not in self._devices:
            raise ValueError("Unknown test device")
        return AppListResponse(apps=[self._app], user_id=0)

    async def app_metadata(self, device: DeviceInfo, app_id: str, user_id: int | None = None) -> AppMetadataResponse:
        await self.list_apps(device)
        if app_id != self._app.app_id or user_id not in (None, 0):
            raise ValueError("Unknown test application")
        return AppMetadataResponse(app=self._app, state="ready", message="Synthetic test application")

    async def foreground_app(self, device: DeviceInfo) -> AppInfo:
        return (await self.list_apps(device)).apps[0]

    async def capabilities(
        self,
        device: DeviceInfo,
        app_id: str,
        user_id: int | None = None,
        *,
        process_pid=None,
    ) -> CapabilityResponse:
        await self.app_metadata(device, app_id, user_id)
        definitions = android_definitions()
        capabilities = []
        for group in ("cpu", "memory", "fps", "network"):
            metrics = [d for d in definitions.values() if d.group == group]
            capabilities.append(
                MetricCapability(
                    group=group,
                    state="available",
                    definitions=metrics,
                    message="Synthetic test data",
                )
            )
        capabilities.append(
            MetricCapability(
                group="energy",
                state="unsupported",
                reason_code="android_energy_not_supported",
            )
        )
        return CapabilityResponse(
            device_id=device.device_id,
            app_id=app_id,
            user_id=0,
            app=self._app,
            capabilities=capabilities,
            processes=[self._target],
            checked_at=datetime.now(timezone.utc).isoformat(),
        )

    async def _validate_app_identity(self, device, app):
        await self.app_metadata(device, app.app_id, app.user_id)
        if (app.uid, app.version) != (self._app.uid, self._app.version):
            raise ValueError("Test application identity changed")

    async def processes(self, device, app):
        await self.app_metadata(device, app.app_id, app.user_id)
        return [self._target]

    async def create_collector(self, plan: CapturePlan):
        return FakeAndroidCollector(plan)


class FakeAndroidCollector:
    def __init__(self, plan: CapturePlan):
        self.plan = plan
        self.clock = CollectionClock()
        self._stop = asyncio.Event()
        self._started = False

    async def events(self) -> AsyncIterator[CollectionEvent]:
        if self._started:
            raise RuntimeError("Collector already started")
        self._started = True
        ids = [d.metric_id for d in self.plan.definitions]
        ts, elapsed, _ = self.clock.stamp()
        yield CollectionStateEvent(
            metric_ids=ids,
            ts=ts,
            elapsed_sec=elapsed,
            state="collecting",
            source_epoch=0,
            metadata={"test_fixture": True},
        )
        previous = time.monotonic_ns()
        values = {
            "android_cpu_usage": 12.5,
            "android_rss_mib": 150,
            "android_pss_mib": 95,
            "android_screen_fps": 60,
            "android_uid_rx_kibps": 50,
            "android_uid_tx_kibps": 25,
            "android_uid_total_kibps": 75,
        }
        while not self._stop.is_set():
            at = time.monotonic_ns()
            ts, elapsed, window = self.clock.stamp(at, at - previous)
            for definition in self.plan.definitions:
                yield CollectionSample(
                    metric_id=definition.metric_id,
                    ts=ts,
                    elapsed_sec=elapsed,
                    window_sec=window,
                    value=values[definition.metric_id],
                    quality="valid",
                    source_epoch=0,
                    metadata={"test_fixture": True},
                )
            previous = at
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=1)
            except TimeoutError:
                pass
        ts, elapsed, _ = self.clock.stamp()
        yield CollectionStateEvent(
            metric_ids=ids,
            ts=ts,
            elapsed_sec=elapsed,
            state="stopped",
            source_epoch=0,
            metadata={"test_fixture": True},
        )

    async def stop(self) -> None:
        self._stop.set()
