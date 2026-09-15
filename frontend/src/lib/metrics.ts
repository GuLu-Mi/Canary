import type { MetricDefinition } from "../api/types";

export const CHART_DEFINITIONS: Record<
  string,
  {
    title: string;
    unit: string;
    order?: number;
    scope?: MetricDefinition["scope"];
    meaning?: string;
    context?: string;
    selectionScope?: string;
    padTrailingZeroGap?: boolean;
    hideExtrema?: boolean;
    latestValueLabel?: string;
  }
> = {
  cpu_usage: { title: "CPU 使用率", unit: "%", order: 10, scope: "main_process" },
  phys_footprint_mb: { title: "内存占用", unit: "MiB", order: 20, meaning: "Footprint", scope: "main_process" },
  resident_size_mb: { title: "常驻内存", unit: "MiB", order: 30, meaning: "RSS", scope: "main_process" },
  app_fps: { title: "屏幕帧率", unit: "FPS", order: 40, scope: "device", context: "设备屏幕", selectionScope: "" },
  app_network_kbps: { title: "网络", unit: "KiB/s", order: 50, scope: "main_process", padTrailingZeroGap: true },
  android_cpu_usage: { title: "CPU 使用率", unit: "%", order: 10, scope: "main_process" },
  android_pss_mib: { title: "内存占用", unit: "MiB", order: 20, meaning: "PSS", scope: "main_process" },
  android_rss_mib: { title: "常驻内存", unit: "MiB", order: 30, meaning: "RSS", scope: "main_process" },
  android_screen_fps: { title: "屏幕帧率", unit: "FPS", order: 40, scope: "device", context: "设备屏幕", selectionScope: "" },
  android_uid_total_kibps: { title: "网络", unit: "KiB/s", order: 50, scope: "app_uid" },
  app_energy_impact: {
    title: "应用累计耗电",
    unit: "分",
    order: 60,
    scope: "main_process",
    hideExtrema: true,
    latestValueLabel: "当前累计",
  },
};

export function isHiddenMetric(metricName: string): boolean {
  return /^android_uid_(rx|tx)_kibps$/.test(metricName);
}

export function prettyMetricName(metricName: string): string {
  if (CHART_DEFINITIONS[metricName]) return CHART_DEFINITIONS[metricName].title;
  return metricName
    .replace(/_/g, " ")
    .replace(/\./g, " / ")
    .replace(/\b\w/g, (ch: string) => ch.toUpperCase());
}
const SCOPE_LABELS: Partial<Record<MetricDefinition["scope"], string>> = {
  device: "设备",
  main_process: "主进程",
  selected_process: "所选进程",
  app_uid: "应用",
  shared_uid: "共享 UID",
};

// Definitions provide labels, units and order; UI metadata supplies scope context.
export function metricPresentation(metricName: string, definition?: MetricDefinition) {
  const known = CHART_DEFINITIONS[metricName];
  const title = definition?.label || known?.title || prettyMetricName(metricName);
  const scope = definition?.scope ?? known?.scope;
  const context = known?.context ?? [known?.meaning, scope && SCOPE_LABELS[scope]].filter(Boolean).join(" · ");
  const selectionScope = known?.selectionScope ?? context;
  return {
    title,
    context,
    selectionTitle: selectionScope ? `${title}（${selectionScope}）` : title,
    unit: definition?.unit ?? known?.unit ?? "",
    order: definition?.order ?? known?.order ?? Number.MAX_SAFE_INTEGER,
  };
}

export const METRIC_OPTIONS = [
  { value: "cpu", label: "CPU" },
  {
    value: "memory",
    label: "内存",
  },
  { value: "fps", label: "屏幕帧率" },
  { value: "network", label: "网络" },
  { value: "energy", label: "耗电" },
] as const;

export type MetricOptionValue = (typeof METRIC_OPTIONS)[number]["value"];

export function metricOptionsForPlatform(platform?: string) {
  return METRIC_OPTIONS.filter((option) => platform !== "android" || option.value !== "energy");
}

export function memoryThresholdLabel(platform?: string): string {
  const metric = CHART_DEFINITIONS[platform === "android" ? "android_rss_mib" : "phys_footprint_mb"];
  return `${metric.title}告警阈值（${metric.unit}）`;
}
