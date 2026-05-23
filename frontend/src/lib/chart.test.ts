import { describe, expect, it } from "vitest";
import { buildChartSpecs, buildGapAwareLineData, buildMetricChartOption, buildRenderChartData, pickLabelStep } from "./chart";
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

  it("starts a delayed CPU series at the first measured sample", () => {
    const detail = {
      ...sessionDetailFixture,
      session: {
        ...sessionDetailFixture.session,
        started_at: "2026-05-19 12:00:00",
        ended_at: "2026-05-19 12:03:00",
      },
      metrics: {
        ...sessionDetailFixture.metrics,
        cpu_usage: [
          { ts: "2026-05-19 12:01:00", value: 15, unit: "%", payload: {} },
          { ts: "2026-05-19 12:02:00", value: 25, unit: "%", payload: {} },
        ],
      },
    };
    const spec = buildChartSpecs(detail).find((item) => item.metricName === "cpu_usage");
    const chart = buildRenderChartData(detail, spec!);

    expect(chart.hasData).toBe(true);
    expect(chart.polyline.split(" ")).toHaveLength(2);
  });

  it("breaks line data across lifecycle gaps while keeping measured zero samples", () => {
    const points = [
      { ts: "2026-05-19 12:00:00", value: 0, unit: "%", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 25, unit: "%", payload: {} },
    ];

    expect(
      buildGapAwareLineData(
        points,
        [
          {
            start_ts: "2026-05-19 12:00:20",
            end_ts: "2026-05-19 12:00:40",
            stream_name: "sysmon",
            reason: "stream-interrupted",
            message: null,
          },
        ],
        sessionDetailFixture,
      ),
    ).toEqual([
      [0, 0],
      [20, null],
      [40, null],
      [60, 25],
    ]);
  });

  it("builds an interactive gap-aware ECharts option", () => {
    const detail = {
      ...sessionDetailFixture,
      metric_gaps: {
        cpu_usage: [
          {
            start_ts: "2026-05-19 12:00:20",
            end_ts: "2026-05-19 12:00:40",
            stream_name: "sysmon" as const,
            reason: "stream-interrupted" as const,
            message: null,
          },
        ],
      },
    };
    const spec = buildChartSpecs(detail).find((item) => item.metricName === "cpu_usage");
    const option = buildMetricChartOption(detail, spec!) as {
      dataZoom: Array<Record<string, unknown>>;
      series: Array<Record<string, unknown>>;
    };

    expect(option.dataZoom).toEqual(expect.arrayContaining([expect.objectContaining({ type: "inside" })]));
    // dataZoom 必须设 minValueSpan: 1，限制最小可视窗口为 1 秒，禁止放大到亚秒级
    for (const dz of option.dataZoom) {
      expect(dz.minValueSpan).toBe(1);
    }
    expect(option.series[0]).toMatchObject({
      type: "line",
      connectNulls: false,
      sampling: "lttb",
    });
    expect(option.series[0].data).toEqual(expect.arrayContaining([[20, null], [40, null]]));
    expect(option.series[0].markArea).toMatchObject({
      data: [[{ xAxis: 20 }, { xAxis: 40 }]],
    });
  });

  describe("pickLabelStep", () => {
    it("returns the smallest nice step (1s) for sub-second visible spans", () => {
      // 配合 dataZoom.minValueSpan=1，可视区最小 1 秒；非法输入回落到最小档位
      expect(pickLabelStep(0)).toBe(1);
      expect(pickLabelStep(-5)).toBe(1);
      expect(pickLabelStep(Number.NaN)).toBe(1);
    });

    it("picks a step so that visible range yields roughly TARGET_LABEL_COUNT ticks", () => {
      // 35s 可视 → raw=4.4 → 向上对齐到 5
      expect(pickLabelStep(35)).toBe(5);
      // 340s 可视 → raw=42.5 → 向上对齐到 60
      expect(pickLabelStep(340)).toBe(60);
      // 8s 可视 → raw=1 → 1
      expect(pickLabelStep(8)).toBe(1);
      // 16s 可视 → raw=2 → 2
      expect(pickLabelStep(16)).toBe(2);
      // 90s 可视 → raw=11.25 → 15
      expect(pickLabelStep(90)).toBe(15);
      // 1 小时可视 → raw=450 → 600
      expect(pickLabelStep(3600)).toBe(600);
    });

    it("caps at the largest nice step (7200s) for huge visible spans", () => {
      // 大于阶梯顶端任何项时退化到最大档位
      expect(pickLabelStep(1_000_000)).toBe(7200);
    });
  });
});
