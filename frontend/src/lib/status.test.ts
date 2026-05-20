import { describe, expect, it } from "vitest";
import { STATUS_LABELS, statusLabel } from "./status";

describe("status labels", () => {
  it("keeps the legacy Chinese labels", () => {
    expect(STATUS_LABELS.running).toBe("采集中");
    expect(STATUS_LABELS.finished).toBe("已完成");
    expect(statusLabel("error")).toBe("失败");
  });

  it("falls back for unknown or empty statuses", () => {
    expect(statusLabel("custom")).toBe("custom");
    expect(statusLabel(null)).toBe("-");
  });
});
