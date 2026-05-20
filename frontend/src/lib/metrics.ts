export const CHART_DEFINITIONS: Record<
  string,
  {
    title: string;
    unit: string;
    padTrailingZeroGap?: boolean;
    hideExtrema?: boolean;
    latestValueLabel?: string;
  }
> = {
  cpu_usage: { title: "CPU 使用率", unit: "%" },
  phys_footprint_mb: { title: "物理内存", unit: "MB" },
  resident_size_mb: { title: "常驻内存", unit: "MB" },
  app_network_kbps: { title: "网络", unit: "KB/s", padTrailingZeroGap: true },
  app_fps: { title: "屏幕帧率", unit: "FPS" },
  app_energy_impact: { title: "应用累计耗电", unit: "分", hideExtrema: true, latestValueLabel: "当前累计" },
  battery_temp_c: { title: "电池温度", unit: "℃" },
};

export function isHiddenMetric(metricName: string): boolean {
  return (
    metricName === "battery_current_ma" ||
    metricName === "battery_level" ||
    metricName === "battery_voltage_mv" ||
    metricName === "virtual_size_mb" ||
    metricName.startsWith("energy")
  );
}

export function prettyMetricName(metricName: string): string {
  if (CHART_DEFINITIONS[metricName]) return CHART_DEFINITIONS[metricName].title;
  return metricName
    .replace(/_/g, " ")
    .replace(/\./g, " / ")
    .replace(/\b\w/g, (ch: string) => ch.toUpperCase());
}
