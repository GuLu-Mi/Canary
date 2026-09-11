import { describe, expect, it } from "vitest";
import {
  formatAxisNumber,
  formatDuration,
  formatMetricValue,
  formatSummary,
  niceStep,
  parseTimestamp,
} from "./format";

describe("format utilities", () => {
  it("parses backend Beijing timestamps without browser timezone ambiguity", () => {
    expect(parseTimestamp("2026-05-19 12:00:00")).toBe(Date.parse("2026-05-19T12:00:00+08:00"));
    expect(parseTimestamp("2026-05-19T04:00:00Z")).toBe(Date.parse("2026-05-19T04:00:00+00:00"));
    expect(parseTimestamp("")).toBeNull();
  });

  it("formats summaries and metric values with metric precision", () => {
    expect(formatSummary(1.2, "MB")).toBe("1.20MB");
    expect(formatSummary(null, "MB")).toBe("-");
    expect(formatAxisNumber(12.345, 1)).toBe("12.3");
    expect(formatMetricValue(12.345, "%", 0.1)).toBe("12.35%");
  });

  it("formats durations using the Chinese labels", () => {
    expect(formatDuration(12.34, 1)).toBe("12.3秒");
    expect(formatDuration(125, 1)).toBe("2分5秒");
    expect(formatDuration(3660, 1)).toBe("1小时1分");
  });

  it("computes nice steps for chart axes", () => {
    expect(niceStep(93, 5)).toBe(50);
    expect(niceStep(0, 5)).toBe(1);
  });
});

it('formats exact UTC timestamps for display without exposing ISO fractions',async()=>{
 const {formatTimestamp}=await import('./format');
 const value=formatTimestamp('2026-09-11T04:05:06.123456+00:00');
 expect(value).not.toContain('T');
 expect(value).not.toContain('.123456');
 expect(value).toContain('2026');
 expect(formatTimestamp(null)).toBe('—');
 expect(parseTimestamp('2026-09-11T04:05:06.123456+00:00')).toBe(Date.parse('2026-09-11T04:05:06.123Z'));
});
