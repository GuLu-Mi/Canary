import { describe, expect, it } from "vitest";
import { CHART_DEFINITIONS, isHiddenMetric, prettyMetricName } from "./metrics";

describe("metric definitions", () => {
  it("keeps the legacy chart labels and units", () => {
    expect(CHART_DEFINITIONS.cpu_usage).toEqual({ title: "CPU 使用率", unit: "%" });
    expect(CHART_DEFINITIONS.app_network_kbps).toMatchObject({ title: "网络", unit: "KB/s", padTrailingZeroGap: true });
    expect(CHART_DEFINITIONS.app_energy_impact).toMatchObject({ title: "应用累计耗电", unit: "分", hideExtrema: true });
  });

  it("hides low-level metrics that the old UI hid", () => {
    expect(isHiddenMetric("battery_level")).toBe(true);
    expect(isHiddenMetric("virtual_size_mb")).toBe(true);
    expect(isHiddenMetric("energy_impact")).toBe(true);
    expect(isHiddenMetric("cpu_usage")).toBe(false);
  });

  it("formats unknown metric names like the old UI", () => {
    expect(prettyMetricName("custom.metric_name")).toBe("Custom / Metric Name");
  });
});
