from __future__ import annotations

import asyncio
import time
from typing import Protocol

from ..collectors.base import Collector
from ..schemas import (
    AppInfo,
    AppListResponse,
    AppMetadataResponse,
    CapabilityResponse,
    CapturePlan,
    CaptureRequest,
    DeviceInfo,
    DiscoveryResult,
    Platform,
    ProviderStatus,
)


class MobileProvider(Protocol):
    platform: Platform

    async def discover(self) -> list[DeviceInfo]: ...
    async def status(self) -> ProviderStatus: ...
    async def list_apps(self, device: DeviceInfo) -> AppListResponse: ...
    async def foreground_app(self, device: DeviceInfo) -> AppInfo: ...
    async def app_metadata(self, device: DeviceInfo, app_id: str, user_id: int | None) -> AppMetadataResponse: ...
    async def capabilities(
        self, device: DeviceInfo, app_id: str, user_id: int | None, process_pid: int | None = None
    ) -> CapabilityResponse: ...
    async def preflight(self, request: CaptureRequest) -> CapturePlan: ...
    async def create_collector(self, plan: CapturePlan) -> Collector: ...


class ProviderRegistry:
    def __init__(self, providers: list[MobileProvider]):
        self.providers = providers
        self._owners: dict[str, MobileProvider] = {}
        self._cached: DiscoveryResult | None = None
        self._cached_at = 0.0
        self._inflight: asyncio.Task | None = None

    async def discover(self, force: bool = False) -> DiscoveryResult:
        if not force and self._cached and time.monotonic() - self._cached_at < 5:
            return self._cached
        if self._inflight is None or self._inflight.done():
            self._inflight = asyncio.create_task(self._discover())
        return await asyncio.shield(self._inflight)

    async def _discover(self) -> DiscoveryResult:
        async def one(provider):
            try:
                async with asyncio.timeout(30):
                    status = await provider.status()
                    devices = await provider.discover() if status.state == "ready" else []
                return provider, status, devices
            except Exception as exc:
                return provider, ProviderStatus(platform=provider.platform, state="error", message=str(exc)), []

        results = await asyncio.gather(*(one(p) for p in self.providers))
        self._owners = {device.device_id: provider for provider, _, devices in results for device in devices}
        self._cached = DiscoveryResult(
            devices=[d for _, _, devices in results for d in devices], providers=[status for _, status, _ in results]
        )
        self._cached_at = time.monotonic()
        return self._cached

    def for_device(self, device_id: str) -> MobileProvider:
        try:
            return self._owners[device_id]
        except KeyError as exc:
            raise LookupError(f"设备未找到，请刷新设备列表：{device_id}") from exc
