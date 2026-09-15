import { describe, expect, it } from "vitest";
import { CHART_DEFINITIONS, isHiddenMetric, prettyMetricName } from "./metrics";

describe("metric definitions", () => {
  it("keeps CPU and network labels, units and chart behavior", () => {
    expect(CHART_DEFINITIONS.cpu_usage).toMatchObject({ title: "CPU 使用率", unit: "%" });
    expect(CHART_DEFINITIONS.app_network_kbps).toMatchObject({ title: "网络", unit: "KiB/s", padTrailingZeroGap: true });
    expect(CHART_DEFINITIONS.app_energy_impact).toMatchObject({ title: "应用累计耗电", unit: "分", hideExtrema: true });
  });

  it("shows network totals without duplicate receive/send charts", () => {
    expect(isHiddenMetric("android_uid_rx_kibps")).toBe(true);
    expect(isHiddenMetric("android_uid_tx_kibps")).toBe(true);
    expect(isHiddenMetric("android_uid_total_kibps")).toBe(false);
    expect(isHiddenMetric("cpu_usage")).toBe(false);
  });

  it("formats unknown metric names for display", () => {
    expect(prettyMetricName("custom.metric_name")).toBe("Custom / Metric Name");
  });
});
