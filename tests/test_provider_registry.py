import asyncio

import pytest

from canary.schemas import DeviceInfo, ProviderStatus


class Provider:
    def __init__(self, platform, fail=False):
        self.platform, self.fail, self.calls = platform, fail, 0

    async def status(self):
        return ProviderStatus(platform=self.platform, state="ready")

    async def discover(self):
        self.calls += 1
        await asyncio.sleep(0.01)
        if self.fail:
            raise RuntimeError("discovery failed")
        return [DeviceInfo(device_id=self.platform, platform=self.platform, name="phone")]


@pytest.mark.asyncio
async def test_one_provider_failure_does_not_hide_other_devices():
    from canary.adapters.registry import ProviderRegistry

    registry = ProviderRegistry([Provider("ios", fail=True), Provider("android")])
    result = await registry.discover()
    assert [d.platform for d in result.devices] == ["android"]
    assert next(p for p in result.providers if p.platform == "ios").state == "error"
    assert registry.for_device("android").platform == "android"
    with pytest.raises(LookupError):
        registry.for_device("missing")


@pytest.mark.asyncio
async def test_manual_refresh_bypasses_cache_but_deduplicates_inflight():
    from canary.adapters.registry import ProviderRegistry

    provider = Provider("ios")
    registry = ProviderRegistry([provider])
    await registry.discover()
    await registry.discover()
    assert provider.calls == 1
    await asyncio.gather(registry.discover(force=True), registry.discover(force=True))
    assert provider.calls == 2
