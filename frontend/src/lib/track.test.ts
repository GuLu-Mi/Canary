import { describe, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import {
  buildGapAwareLineData,
  buildMetricChartOption,
  buildChartSpecs,
  readMetricAt,
  sessionDurationSeconds,
  pickLabelStep,
} from "./chart";

describe("performance track data", () => {
  it("reduces time-label density for a narrow plot", () => {
    expect(pickLabelStep(60, 1)).toBe(60);
    expect(pickLabelStep(60, 8)).toBe(10);
  });
  it("uses a single session duration even when metrics end at different times", () => {
    const duration = sessionDurationSeconds(sessionDetailFixture);
    expect(duration).toBe(120);
    for (const spec of buildChartSpecs(sessionDetailFixture)) {
      const option = buildMetricChartOption(sessionDetailFixture, spec, {
        duration,
      });
      expect(option.xAxis).toMatchObject({ min: 0, max: 120 });
    }
  });
  it("ends axes at the actual end without rounding or extending to a late sample", () => {
    const detail = structuredClone(sessionDetailFixture);
    detail.session.ended_at = "2026-05-19 12:03:10";
    detail.metrics.cpu_usage.push({ ts: "2026-05-19 12:04:00", elapsed_sec: 240, window_sec: 1, value: 22 });
    expect(sessionDurationSeconds(detail)).toBe(190);
    for (const spec of buildChartSpecs(detail)) {
      expect(buildMetricChartOption(detail, spec).xAxis).toMatchObject({
        min: 0,
        max: 190,
      });
    }
    detail.session.ended_at = "2026-05-19 12:00:12";
    expect(sessionDurationSeconds(detail)).toBe(12);
  });
  it("reads the latest actual sample at or before the cursor without interpolating", () => {
    expect(readMetricAt(sessionDetailFixture, "cpu_usage", 30)?.value).toBe(10);
    expect(readMetricAt(sessionDetailFixture, "cpu_usage", 60)?.value).toBe(40);
    expect(
      readMetricAt(sessionDetailFixture, "app_network_kbps", 0),
    ).toBeNull();
  });
  it("preserves explicit nulls and interruption gaps instead of treating them as zero", () => {
    const detail = structuredClone(sessionDetailFixture);
    detail.metrics.cpu_usage.splice(1, 0, {
      ts: "2026-05-19 12:00:30", elapsed_sec: 30, window_sec: 1,
      value: null,
    } as never);
    expect(
      buildGapAwareLineData(detail.metrics.cpu_usage, [], detail),
    ).toContainEqual([30, null]);
    expect(readMetricAt(detail, "cpu_usage", 35)).toBeNull();
    detail.metric_gaps = {
      cpu_usage: [
        {
          start_ts: "2026-05-19 12:00:15",
          end_ts: "2026-05-19 12:00:25",
        } as never,
      ],
    };
    expect(readMetricAt(detail, "cpu_usage", 20)).toBeNull();
    expect(readMetricAt(detail, "cpu_usage", 28)).toBeNull();
    expect(readMetricAt(detail, "cpu_usage", 60)?.value).toBe(40);
  });
});
