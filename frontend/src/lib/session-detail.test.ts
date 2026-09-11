import { describe, expect, it } from "vitest";
import { readMetricAt, buildGapAwareLineData } from "./chart";
import { applySessionEvent, type SessionSocketEvent } from "./session-detail";
import { sessionDetailFixture } from "../test/fixtures";

describe("frame window revisions", () => {
  const firstWindow = { ts: "2026-05-19 12:00:01", elapsed_sec: 1, window_sec: 1, value: 20, source_epoch: 1, payload: {} };
  const nextWindow = { ...firstWindow, ts: "2026-05-19 12:00:02", elapsed_sec: 2, value: 30 };
  const detail = { ...sessionDetailFixture, metrics: { android_screen_fps: [firstWindow, nextWindow] } };
  const revision: SessionSocketEvent = {
    ...firstWindow, type: "metric.sample", metric_name: "android_screen_fps", value: 24,
    payload: { window_revision: 1 },
  };

  it("replaces an existing window with its corrected full value and retains chart order", () => {
    const updated = applySessionEvent(detail, revision);
    expect(updated.metrics.android_screen_fps).toEqual([{ ...firstWindow, value: 24, payload: { window_revision: 1 } }, nextWindow]);
    expect(updated.session.sample_count).toBe(detail.session.sample_count);
    expect(detail.metrics.android_screen_fps[0].value).toBe(20);
  });

  it("ignores revisions for another epoch or a window absent from the snapshot", () => {
    expect(applySessionEvent(detail, { ...revision, source_epoch: 2 })).toBe(detail);
    expect(applySessionEvent(detail, { ...revision, ts: "2026-05-19 12:00:00" })).toBe(detail);
  });

  it("keeps duplicate and stale revisions from replacing the latest window", () => {
    const updated = applySessionEvent(detail, { ...revision, value: 26, payload: { window_revision: 2 } });
    expect(applySessionEvent(updated, { ...revision, value: 26, payload: { window_revision: 2 } })).toBe(updated);
    expect(applySessionEvent(updated, revision)).toBe(updated);
    expect(updated.metrics.android_screen_fps.map(point => point.value)).toEqual([26, 30]);
  });

  it("appends a newly sampled window without a revision", () => {
    const updated = applySessionEvent(detail, {
      ...revision, ts: "2026-05-19 12:00:03", elapsed_sec: 3, value: 40, payload: {},
    });
    expect(updated.metrics.android_screen_fps.map(point => [point.elapsed_sec, point.value])).toEqual([[1, 20], [2, 30], [3, 40]]);
  });
});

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
        elapsed_sec: index,
        window_sec: 1,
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
        elapsed_sec: index,
        window_sec: 1,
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

it("tracks switching as a data gap and clears the transition message on recovery", () => {
  const initial = {
    ...sessionDetailFixture,
    metric_gaps: {}, metric_states: {},
    metrics: { app_fps: [{ ts: "2026-05-19 12:00:10", elapsed_sec: 10, window_sec: 1, value: 25, unit: "FPS" }] },
  };
  const switching = applySessionEvent(initial, {
    type: "metric.state", metric_ids: ["app_fps"], state: "switching", ts: "2026-05-19 12:00:20",
    elapsed_sec: 20, source_epoch: 1, reason: "正在切换到小窗画面",
  });
  expect(switching.metric_states.app_fps).toMatchObject({ state: "switching", message: "正在切换到小窗画面" });
  expect(switching.metric_gaps.app_fps).toEqual([{
    start_ts: "2026-05-19 12:00:20", end_ts: null, stream_name: "app_fps", reason: "switching", message: "正在切换到小窗画面",
  }]);
  expect(readMetricAt(switching, "app_fps", 21)).toBeNull();
  const collecting = applySessionEvent(switching, {
    type: "metric.state", metric_ids: ["app_fps"], state: "collecting", ts: "2026-05-19 12:00:22",
    elapsed_sec: 22, source_epoch: 1,
  });
  expect(collecting.metric_states.app_fps).toMatchObject({ state: "collecting", message: null });
  expect(collecting.metric_gaps.app_fps[0].end_ts).toBe("2026-05-19 12:00:22");
  expect(readMetricAt(collecting, "app_fps", 23)).toBeNull();
  const sampled = applySessionEvent(collecting, {
    type: "metric.sample", metric_name: "app_fps", ts: "2026-05-19 12:00:24", elapsed_sec: 24, window_sec: 1, value: 27,
  });
  expect(readMetricAt(sampled, "app_fps", 24)?.value).toBe(27);
  expect(buildGapAwareLineData(sampled.metrics.app_fps, sampled.metric_gaps.app_fps, sampled)).toEqual([
    [10, 25], [20, null], [22, null], [24, 27],
  ]);
  expect(initial.metric_gaps).toEqual({});
  expect(initial.metrics.app_fps).toHaveLength(1);
});

it.each(["waiting_target", "gap"] as const)("closes switching before opening a %s gap", (state) => {
  const initial = { ...sessionDetailFixture, metric_gaps: {}, metric_states: {} };
  const switching = applySessionEvent(initial, {
    type: "metric.state", metric_ids: ["app_fps"], state: "switching", ts: "2026-05-19 12:00:20",
    elapsed_sec: 20, source_epoch: 1, reason: "画面切换中",
  });
  const stillSwitching = applySessionEvent(switching, {
    type: "metric.state", metric_ids: ["app_fps"], state: "switching", ts: "2026-05-19 12:00:21",
    elapsed_sec: 21, source_epoch: 1, reason: "等待小窗画面",
  });
  const waiting = applySessionEvent(stillSwitching, {
    type: "metric.state", metric_ids: ["app_fps"], state, ts: "2026-05-19 12:00:23",
    elapsed_sec: 23, source_epoch: 1, reason: "当前画面暂未提供帧率",
  });
  expect(waiting.metric_gaps.app_fps).toEqual([
    { start_ts: "2026-05-19 12:00:20", end_ts: "2026-05-19 12:00:23", stream_name: "app_fps", reason: "switching", message: "画面切换中" },
    { start_ts: "2026-05-19 12:00:23", end_ts: null, stream_name: "app_fps", reason: state, message: "当前画面暂未提供帧率" },
  ]);
  const collecting = applySessionEvent(waiting, {
    type: "metric.state", metric_ids: ["app_fps"], state: "collecting", ts: "2026-05-19 12:00:30",
    elapsed_sec: 30, source_epoch: 1,
  });
  expect(collecting.metric_gaps.app_fps.every(gap => gap.end_ts !== null)).toBe(true);
  expect(collecting.metric_states.app_fps.message).toBeNull();
});

it.each([
  ["gap", "网络数据读取失败，请检查设备连接"],
  ["waiting_target", "当前画面暂未提供帧率"],
] as const)("keeps an open %s and its message during a retry until collection resumes", (state, message) => {
  const initial = {
    ...sessionDetailFixture,
    metric_gaps: {}, metric_states: {},
    metrics: { app_fps: [{ ts: "2026-05-19 12:00:10", elapsed_sec: 10, window_sec: 1, value: 25, unit: "FPS" }] },
  };
  const active = applySessionEvent(initial, {
    type: "metric.state", metric_ids: ["app_fps"], state: "collecting", ts: "2026-05-19 12:00:10",
    elapsed_sec: 10, source_epoch: 1,
  });
  const interrupted = applySessionEvent(active, {
    type: "metric.state", metric_ids: ["app_fps"], state, ts: "2026-05-19 12:00:20",
    elapsed_sec: 20, source_epoch: 1, reason: message,
  });
  const starting = applySessionEvent(interrupted, {
    type: "metric.state", metric_ids: ["app_fps"], state: "starting", ts: "2026-05-19 12:00:25",
    elapsed_sec: 25, source_epoch: 1, reason: "正在准备采集",
  });
  expect(starting.metric_gaps.app_fps).toEqual([{
    start_ts: "2026-05-19 12:00:20", end_ts: null, stream_name: "app_fps", reason: state, message,
  }]);
  expect(starting.metric_states.app_fps).toMatchObject({ state, message, last_event_ts: "2026-05-19 12:00:25" });
  expect(readMetricAt(starting, "app_fps", 26)).toBeNull();
  const collecting = applySessionEvent(starting, {
    type: "metric.state", metric_ids: ["app_fps"], state: "collecting", ts: "2026-05-19 12:00:27",
    elapsed_sec: 27, source_epoch: 1,
  });
  expect(collecting.metric_gaps.app_fps[0].end_ts).toBe("2026-05-19 12:00:27");
  expect(collecting.metric_states.app_fps).toMatchObject({ state: "collecting", message: null });
  expect(interrupted.metric_gaps.app_fps[0].end_ts).toBeNull();
  expect(interrupted.metric_states.app_fps.last_event_ts).toBe("2026-05-19 12:00:20");
});

it("shows preparation normally when no data gap is open", () => {
  const starting = applySessionEvent({ ...sessionDetailFixture, metric_gaps: {}, metric_states: {} }, {
    type: "metric.state", metric_ids: ["app_fps"], state: "starting", ts: "2026-05-19 12:00:10",
    elapsed_sec: 10, source_epoch: 1, reason: "正在准备采集",
  });
  expect(starting.metric_states.app_fps).toMatchObject({ state: "starting", message: "正在准备采集" });
  expect(starting.metric_gaps.app_fps).toEqual([]);
});
