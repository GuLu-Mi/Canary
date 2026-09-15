from __future__ import annotations

import math
import uuid

from .schemas import MetricDefinition, Platform

GROUP_ORDER = ("cpu", "memory", "fps", "network", "energy")
CPU_METRIC_IDS = frozenset({"cpu_usage", "android_cpu_usage"})


def is_valid_cpu_window(value: float, window_sec: float, quality: str) -> bool:
    return quality == "valid" and math.isfinite(value) and 0 <= value <= 100 and math.isfinite(window_sec) and window_sec > 0


def device_id_for(platform: Platform, native_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"canary:{platform}:{native_id}"))


def ios_definitions(groups: list[str]) -> list[MetricDefinition]:
    values = [
        ("cpu_usage", "cpu", "CPU 使用率", "%", "main_process", "instruments.sysmon.cpu_time", "whole_device", "rate", 10),
        ("phys_footprint_mb", "memory", "内存占用", "MiB", "main_process", "instruments.physFootprint", "bytes/1048576", "gauge", 20),
        ("resident_size_mb", "memory", "常驻内存", "MiB", "main_process", "instruments.memResidentSize", "bytes/1048576", "gauge", 30),
        ("app_fps", "fps", "屏幕帧率", "FPS", "device", "instruments.graphics", "frames_per_second", "rate", 40),
        ("app_network_kbps", "network", "网络", "KiB/s", "main_process", "instruments.network", "bytes/1024/second", "rate", 50),
        (
            "app_energy_impact",
            "energy",
            "应用累计耗电",
            "分",
            "main_process",
            "instruments.energy",
            "energy_impact_score",
            "cumulative",
            60,
        ),
    ]
    return [
        MetricDefinition(
            metric_id=i, group=g, label=l, unit=u, scope=s, source=src, normalization=n, aggregation=a, order=o,
            semantics_version=2 if i == "cpu_usage" else 1,
        )
        for i, g, l, u, s, src, n, a, o in values
        if g in groups
    ]


def is_comparable(left: MetricDefinition, right: MetricDefinition, left_platform: Platform, right_platform: Platform) -> bool:
    keys = ("metric_id", "unit", "scope", "source", "semantics_version", "normalization", "aggregation")
    return left_platform == right_platform and all(getattr(left, key) == getattr(right, key) for key in keys)
