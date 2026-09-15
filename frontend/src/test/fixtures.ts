import type { SessionDetail } from "../api/types";
import { iosCaptureDefinitions } from "./presentation-fixtures";

export const sessionDetailFixture = {
  live: false,
  definitions: iosCaptureDefinitions,
  metric_gaps: {},
  metric_states: {},
  session: {
    id: "session-1",
    session_name: "Baseline session",
    device_id: "TEST-IOS-0001",
    device_name: "测试 iPhone",
    app_id: "com.demo.shopping",
    app_name: "抖音",
    pid: 4321,
    status: "finished",
    metrics: ["cpu", "memory", "fps", "network", "energy"],
    thresholds: {},
    duration_sec: 120,
    started_at: "2026-05-19 12:00:00",
    ended_at: "2026-05-19 12:02:00",
    error_message: null,
    report_html_path: null,
    sample_count: 10,
  },
  summary: {
    cpu_usage: { count: 2, min: 10, max: 40, avg: 25 },
    phys_footprint_mb: { count: 2, min: 300, max: 360, avg: 330 },
    resident_size_mb: { count: 2, min: 200, max: 240, avg: 220 },
    app_network_kbps: { count: 2, min: 80, max: 120, avg: 100 },
    app_fps: { count: 2, min: 58, max: 60, avg: 59 },
    app_energy_impact: { count: 2, min: 1.2, max: 1.8, avg: 1.5 },
  },
  metrics: {
    cpu_usage: [
      { ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 10, unit: "%", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 40, unit: "%", payload: {} },
    ],
    phys_footprint_mb: [
      { ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 300, unit: "MiB", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 360, unit: "MiB", payload: {} },
    ],
    resident_size_mb: [
      { ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 200, unit: "MiB", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 240, unit: "MiB", payload: {} },
    ],
    app_network_kbps: [
      { ts: "2026-05-19 12:00:30", elapsed_sec: 30, window_sec: 1, value: 80, unit: "KiB/s", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 120, unit: "KiB/s", payload: {} },
    ],
    app_fps: [
      { ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 58, unit: "FPS", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 60, unit: "FPS", payload: {} },
    ],
    app_energy_impact: [
      { ts: "2026-05-19 12:00:00", elapsed_sec: 0, window_sec: 1, value: 1.2, unit: "分", payload: {} },
      { ts: "2026-05-19 12:01:00", elapsed_sec: 60, window_sec: 1, value: 1.8, unit: "分", payload: {} },
    ],
  },
  logs: [
    { ts: "2026-05-19 12:00:01", source: "platform", level: "INFO", message: "ok", payload: {} },
  ],
  alerts: [],
} as unknown as SessionDetail;
