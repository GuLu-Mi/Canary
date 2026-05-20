import { describe, expect, it } from "vitest";
import { buildChartSpecs, buildRenderChartData } from "./chart";
import { sessionDetailFixture } from "../test/fixtures";

describe("chart logic", () => {
  it("orders metrics by selected session metrics", () => {
    const specs = buildChartSpecs(sessionDetailFixture);
    expect(specs.map((item) => item.metricName)).toEqual([
      "cpu_usage",
      "phys_footprint_mb",
      "resident_size_mb",
      "app_network_kbps",
      "app_fps",
      "app_energy_impact",
      "battery_temp_c",
    ]);
  });

  it("hides low-level battery and virtual memory metrics", () => {
    const specs = buildChartSpecs({
      ...sessionDetailFixture,
      metrics: {
        ...sessionDetailFixture.metrics,
        battery_level: [{ ts: "2026-05-19 12:00:00", value: 80, unit: "%", payload: {} }],
        virtual_size_mb: [{ ts: "2026-05-19 12:00:00", value: 1024, unit: "MB", payload: {} }],
      },
    });
    expect(specs.some((item) => item.metricName === "battery_level")).toBe(false);
    expect(specs.some((item) => item.metricName === "virtual_size_mb")).toBe(false);
  });

  it("pads network chart to zero at the end", () => {
    const spec = buildChartSpecs(sessionDetailFixture).find((item) => item.metricName === "app_network_kbps");
    const chart = buildRenderChartData(sessionDetailFixture, spec!);
    expect(chart.hasData).toBe(true);
    expect(chart.summaryText).toContain("Min");
    expect(chart.summaryText).toContain("Max");
    expect(chart.polyline).toContain("836");
    expect(chart.lastPoint).toEqual({ x: 836, y: 216 });
  });

  it("returns an empty chart model when a metric has no finite data", () => {
    const chart = buildRenderChartData(sessionDetailFixture, {
      metricName: "cpu_usage",
      title: "CPU 使用率",
      unit: "%",
      points: [{ ts: "2026-05-19 12:00:00", value: undefined as unknown as number, unit: "%", payload: {} }],
    });
    expect(chart.hasData).toBe(false);
    expect(chart.emptyText).toBe("等待数据");
  });
});
