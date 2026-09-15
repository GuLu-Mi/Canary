from __future__ import annotations

METRIC_DEFINITIONS: dict[str, dict[str, str | int]] = {
    "cpu_usage": {"label": "CPU 使用率", "unit": "%", "order": 10},
    "phys_footprint_mb": {"label": "内存占用", "unit": "MiB", "order": 20},
    "resident_size_mb": {"label": "常驻内存", "unit": "MiB", "order": 30},
    "app_fps": {"label": "屏幕帧率", "unit": "FPS", "order": 40},
    "app_network_kbps": {"label": "网络", "unit": "KiB/s", "order": 50},
    "app_energy_impact": {"label": "应用累计耗电", "unit": "分", "order": 60},
    "android_cpu_usage": {"label": "CPU 使用率", "unit": "%", "order": 10},
    "android_pss_mib": {"label": "内存占用", "unit": "MiB", "order": 20},
    "android_rss_mib": {"label": "常驻内存", "unit": "MiB", "order": 30},
    "android_screen_fps": {"label": "屏幕帧率", "unit": "FPS", "order": 40},
    "android_uid_total_kibps": {"label": "网络", "unit": "KiB/s", "order": 50},
}

STATUS_LABELS = {
    "queued": "排队中",
    "starting": "启动中",
    "running": "采集中",
    "stopping": "停止中",
    "finished": "已完成",
    "error": "失败",
}


def metric_label(metric_name: str, fallback: str | None = None) -> str:
    definition = METRIC_DEFINITIONS.get(metric_name)
    if definition:
        return str(definition["label"])
    if fallback:
        return fallback
    return metric_name.replace("_", " ").replace(".", " / ").title()


def metric_order(metric_name: str, fallback: int = 1000) -> int:
    return int(METRIC_DEFINITIONS.get(metric_name, {}).get("order", fallback))


def metric_context(metric_name: str, scope: str = "main_process") -> str | None:
    frame_contexts = {
        "app_fps": "设备屏幕",
        "android_screen_fps": "设备屏幕",
    }
    if metric_name in frame_contexts:
        return frame_contexts[metric_name]
    memory = {"phys_footprint_mb": "Footprint", "android_pss_mib": "PSS", "android_rss_mib": "RSS", "resident_size_mb": "RSS"}
    if metric_name in memory:
        scope_label = {"main_process": "主进程", "selected_process": "所选进程"}.get(scope, scope)
        return f"{memory[metric_name]} · {scope_label}"
    return None


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)
