import { describe, expect, it } from "vitest";
import { applySessionEvent } from "./session-detail";
import { sessionDetailFixture } from "../test/fixtures";

describe("session event reducer", () => {
  it("updates pid for pid-changed without replacing metrics", () => {
    const detail = applySessionEvent(sessionDetailFixture, {
      type: "session.event",
      status: "pid-changed",
      payload: { pid: 1234 },
    });
    expect(detail.session.pid).toBe(1234);
    expect(detail.metrics.cpu_usage.length).toBe(sessionDetailFixture.metrics.cpu_usage.length);
  });

  it("clears pid for pid-lost", () => {
    const detail = applySessionEvent(sessionDetailFixture, {
      type: "session.event",
      status: "pid-lost",
    });
    expect(detail.session.pid).toBeNull();
  });

  it("keeps full live history for non-energy points", () => {
    let detail = sessionDetailFixture;
    for (let index = 0; index < 5002; index += 1) {
      detail = applySessionEvent(detail, {
        type: "metric.sample",
        metric_name: "cpu_usage",
        ts: `2026-05-19 12:00:${String(index % 60).padStart(2, "0")}`,
        value: index,
        unit: "%",
        payload: {},
      });
    }
    expect(detail.metrics.cpu_usage.length).toBe(5004);
    expect(detail.metrics.cpu_usage[0].value).toBe(10);
  });

  it("does not trim cumulative energy points", () => {
    let detail = sessionDetailFixture;
    for (let index = 0; index < 5002; index += 1) {
      detail = applySessionEvent(detail, {
        type: "metric.sample",
        metric_name: "app_energy_impact",
        ts: `2026-05-19 12:00:${String(index % 60).padStart(2, "0")}`,
        value: index,
        unit: "分",
        payload: {},
      });
    }
    expect(detail.metrics.app_energy_impact.length).toBe(5004);
  });

  it("keeps only the latest 500 logs", () => {
    let detail = sessionDetailFixture;
    for (let index = 0; index < 502; index += 1) {
      detail = applySessionEvent(detail, {
        type: "log.event",
        ts: `2026-05-19 12:00:${String(index % 60).padStart(2, "0")}`,
        source: "platform",
        level: "INFO",
        message: `log-${index}`,
        payload: {},
      });
    }
    expect(detail.logs.length).toBe(500);
    expect(detail.logs[0].message).toBe("log-2");
  });

  it("uses snapshot events as the next detail", () => {
    const detail = applySessionEvent(sessionDetailFixture, {
      type: "snapshot",
      detail: {
        ...sessionDetailFixture,
        session: { ...sessionDetailFixture.session, id: "snapshot-session" },
      },
    });
    expect(detail.session.id).toBe("snapshot-session");
  });
});
