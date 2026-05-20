import type { SessionDetail } from "../api/types";

export const sessionDetailFixture = {
  live: false,
  session: {
    id: "session-1",
    session_name: "Baseline session",
    device_udid: "MOCK-00008140",
    bundle_id: "com.demo.shopping",
    pid: 4321,
    status: "finished",
    metrics: ["cpu", "memory", "network", "fps", "battery"],
    thresholds: {},
    duration_sec: 120,
    started_at: "2026-05-19 12:00:00",
    ended_at: "2026-05-19 12:02:00",
    error_message: null,
    node_id: "node-1",
    node_name: "Local node",
    source_type: "local",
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
    battery_temp_c: { count: 2, min: 35.2, max: 35.8, avg: 35.5 },
  },
  metrics: {
    cpu_usage: [
      { ts: "2026-05-19 12:00:00", value: 10, unit: "%", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 40, unit: "%", payload: {} },
    ],
    phys_footprint_mb: [
      { ts: "2026-05-19 12:00:00", value: 300, unit: "MB", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 360, unit: "MB", payload: {} },
    ],
    resident_size_mb: [
      { ts: "2026-05-19 12:00:00", value: 200, unit: "MB", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 240, unit: "MB", payload: {} },
    ],
    app_network_kbps: [
      { ts: "2026-05-19 12:00:30", value: 80, unit: "KB/s", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 120, unit: "KB/s", payload: {} },
    ],
    app_fps: [
      { ts: "2026-05-19 12:00:00", value: 58, unit: "FPS", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 60, unit: "FPS", payload: {} },
    ],
    app_energy_impact: [
      { ts: "2026-05-19 12:00:00", value: 1.2, unit: "分", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 1.8, unit: "分", payload: {} },
    ],
    battery_temp_c: [
      { ts: "2026-05-19 12:00:00", value: 35.2, unit: "℃", payload: {} },
      { ts: "2026-05-19 12:01:00", value: 35.8, unit: "℃", payload: {} },
    ],
  },
  logs: [
    { ts: "2026-05-19 12:00:01", source: "platform", level: "INFO", message: "ok", payload: {} },
  ],
  alerts: [],
} as unknown as SessionDetail;
