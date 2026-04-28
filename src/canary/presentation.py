from __future__ import annotations

from typing import Iterable


METRIC_DEFINITIONS: dict[str, dict[str, str | int]] = {
    "cpu_usage": {"label": "CPU 使用率", "unit": "%", "order": 10},
    "phys_footprint_mb": {"label": "物理内存", "unit": "MB", "order": 20},
    "resident_size_mb": {"label": "常驻内存", "unit": "MB", "order": 30},
    "app_network_kbps": {"label": "网络", "unit": "KB/s", "order": 40},
    "app_fps": {"label": "屏幕帧率", "unit": "FPS", "order": 50},
    "app_energy_impact": {"label": "应用累计耗电", "unit": "分", "order": 60},
    "battery_temp_c": {"label": "电池温度", "unit": "℃", "order": 70},
}

SESSION_METRIC_ORDER: dict[str, list[str]] = {
    "cpu": ["cpu_usage"],
    "memory": ["phys_footprint_mb", "resident_size_mb"],
    "network": ["app_network_kbps"],
    "fps": ["app_fps"],
    "battery": ["app_energy_impact", "battery_temp_c"],
    "energy": ["app_energy_impact"],
}

STATUS_LABELS = {
    "queued": "排队中",
    "starting": "启动中",
    "running": "采集中",
    "stopping": "停止中",
    "finished": "已完成",
    "error": "失败",
}


HIDDEN_EXACT_METRICS = {
    "battery_current_ma",
    "battery_level",
    "battery_voltage_mv",
    "virtual_size_mb",
}

HIDDEN_PREFIXES = ("energy",)


def metric_visible(metric_name: str) -> bool:
    if metric_name in HIDDEN_EXACT_METRICS:
        return False
    return not any(metric_name.startswith(prefix) for prefix in HIDDEN_PREFIXES)


def metric_label(metric_name: str) -> str:
    definition = METRIC_DEFINITIONS.get(metric_name)
    if definition:
        return str(definition["label"])
    if metric_name.startswith("energy"):
        return metric_name.replace("energy", "能耗", 1).replace(".", " / ")
    return metric_name.replace("_", " ").replace(".", " / ").title()


def metric_unit(metric_name: str) -> str:
    definition = METRIC_DEFINITIONS.get(metric_name)
    if definition:
        return str(definition["unit"])
    return ""

def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def ordered_metric_names(selected_metrics: list[str] | None, available_metrics: Iterable[str]) -> list[str]:
    available = [metric_name for metric_name in dict.fromkeys(available_metrics) if metric_visible(metric_name)]
    result: list[str] = []

    def add(metric_name: str) -> None:
        if metric_name in available and metric_name not in result:
            result.append(metric_name)

    for selected in selected_metrics or []:
        for metric_name in SESSION_METRIC_ORDER.get(selected, []):
            add(metric_name)
    known_remaining = sorted(
        (name for name in available if name not in result),
        key=lambda name: int(METRIC_DEFINITIONS.get(name, {}).get("order", 1000)),
    )
    for metric_name in known_remaining:
        add(metric_name)

    return result
