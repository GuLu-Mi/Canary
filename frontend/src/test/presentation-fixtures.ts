import type { MetricDefinition } from "../api/types";

export const iosDefinitions: MetricDefinition[] = [
  { metric_id: "app_fps", group: "fps", label: "屏幕帧率", unit: "FPS", scope: "device", source: "instruments.graphics", order: 40, semantics_version: 1, normalization: "frames_per_second", aggregation: "rate" },
  { metric_id: "resident_size_mb", group: "memory", label: "常驻内存", unit: "MiB", scope: "main_process", source: "instruments.memResidentSize", order: 30, semantics_version: 1, normalization: "bytes/1048576", aggregation: "gauge" },
  { metric_id: "phys_footprint_mb", group: "memory", label: "内存占用", unit: "MiB", scope: "main_process", source: "instruments.physFootprint", order: 20, semantics_version: 1, normalization: "bytes/1048576", aggregation: "gauge" },
];

export const iosCaptureDefinitions: MetricDefinition[] = [
  { metric_id: "cpu_usage", group: "cpu", label: "CPU 使用率", unit: "%", scope: "main_process", source: "instruments.sysmon", order: 10, semantics_version: 1, normalization: "whole_device", aggregation: "gauge" },
  ...iosDefinitions,
  { metric_id: "app_network_kbps", group: "network", label: "网络", unit: "KiB/s", scope: "main_process", source: "instruments.network", order: 50, semantics_version: 1, normalization: "bytes/1024/second", aggregation: "rate" },
  { metric_id: "app_energy_impact", group: "energy", label: "应用累计耗电", unit: "分", scope: "main_process", source: "instruments.energy", order: 60, semantics_version: 1, normalization: "energy_impact_score", aggregation: "cumulative" },
];

export const androidScreenDefinition: MetricDefinition = {
  metric_id: "android_screen_fps", group: "fps", label: "屏幕帧率", unit: "FPS", scope: "device",
  source: "android.surfaceflinger.frametimeline", normalization: "presented_display_frames_per_second",
  aggregation: "rate", order: 40, semantics_version: 1,
};
export const androidDefinitions: MetricDefinition[] = [
  { metric_id: "android_pss_mib", group: "memory", label: "内存占用", unit: "MiB", scope: "main_process", source: "android.meminfo", order: 20, semantics_version: 1, normalization: "kib_to_mib", aggregation: "gauge" },
  { metric_id: "android_rss_mib", group: "memory", label: "常驻内存", unit: "MiB", scope: "main_process", source: "android.proc.status", order: 30, semantics_version: 1, normalization: "kib_to_mib", aggregation: "gauge" },
  androidScreenDefinition,
];
