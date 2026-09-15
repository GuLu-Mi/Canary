import { describe, expect, it } from "vitest";
import { buildChartSpecs } from "./chart";
import { sessionDetailFixture } from "../test/fixtures";
import { androidDefinitions, iosDefinitions } from "../test/presentation-fixtures";

describe("metric presentation", () => {
  it.each([
    [androidDefinitions, ["android_pss_mib", "android_rss_mib", "android_screen_fps"], ["MiB", "MiB", "FPS"], "屏幕帧率"],
    [iosDefinitions, ["phys_footprint_mb", "resident_size_mb", "app_fps"], ["MiB", "MiB", "FPS"], "屏幕帧率"],
  ] as const)("shows current definitions without changing units or samples", (definitions, ids, units, fpsTitle) => {
    const before = structuredClone(definitions);
    const points = [{ ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 128.5, unit: units[0], payload: {} }];
    const specs = buildChartSpecs({ ...sessionDetailFixture, definitions: [...definitions], metrics: { [ids[0]]: points } });
    expect(specs.map(spec => spec.metricName)).toEqual(ids);
    expect(specs.map(spec => spec.title)).toEqual(["内存占用", "常驻内存", fpsTitle]);
    expect(specs.map(spec => spec.unit)).toEqual(units);
    expect(specs[0].points).toBe(points);
    expect(definitions).toEqual(before);
  });

  it("uses definition labels, units and ordering as the chart contract", () => {
    const definition = { ...androidDefinitions[0], metric_id: "custom.memory", label: "自定义内存", unit: "bytes", order: 25 };
    const specs = buildChartSpecs({ ...sessionDetailFixture, definitions: [definition, { ...androidDefinitions[0], label: "进程 PSS", unit: "MB", order: 35 }], metrics: {} });
    expect(specs.map(spec => [spec.metricName, spec.title, spec.unit])).toEqual([
      ["custom.memory", "自定义内存", "bytes"],
      ["android_pss_mib", "进程 PSS", "MB"],
    ]);
  });
});
