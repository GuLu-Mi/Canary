import { describe, expect, it } from "vitest";
import { STATUS_LABELS, statusLabel, metricStatusText } from "./status";

describe("status labels", () => {
  it("shows Chinese session statuses", () => {
    expect(STATUS_LABELS.running).toBe("采集中");
    expect(STATUS_LABELS.finished).toBe("已完成");
    expect(statusLabel("error")).toBe("失败");
  });

  it("falls back for unknown or empty statuses", () => {
    expect(statusLabel("custom")).toBe("custom");
    expect(statusLabel(null)).toBe("-");
  });
});

it("shows the preparation message for a refreshed waiting state", () => {
  expect(metricStatusText({
    state: "waiting", stream_name: "android_screen_fps", message: null,
    first_sample_ts: null, last_sample_ts: null, last_event_ts: null,
  }, "android_screen_fps")).toBe("正在准备采集");
});
