import type { components } from "./schema";

export type AppInfo = components["schemas"]["AppInfo"];
export type DashboardState = components["schemas"]["DashboardState"];
export type DeviceInfo = components["schemas"]["DeviceInfo"];
export type SessionSummary = components["schemas"]["SessionSummary"];
export type SessionCreateRequest =
  components["schemas"]["SessionCreateRequest"];

export interface MetricPoint {
  ts: string;
  value: number | null;
  unit?: string | null;
  payload?: Record<string, unknown>;
}

export interface MetricGap {
  start_ts: string;
  end_ts: string | null;
  stream_name: "sysmon" | "network" | "graphics" | "energy" | "battery";
  reason:
    | "stream-interrupted"
    | "pid-lost"
    | "stream-failed"
    | "temperature-unavailable"
    | "diagnostics-error";
  message?: string | null;
}

export interface MetricCollectionState {
  state:
    | "waiting"
    | "collecting"
    | "interrupted"
    | "failed"
    | "finished"
    | "unavailable";
  stream_name: "sysmon" | "network" | "graphics" | "energy" | "battery";
  first_sample_ts: string | null;
  last_sample_ts: string | null;
  last_event_ts: string | null;
  message?: string | null;
}

export interface LogEntry {
  ts: string;
  source: string;
  level: string;
  message: string;
  payload?: Record<string, unknown>;
}

export interface AlertEntry {
  ts: string;
  level: string;
  metric_name: string;
  message: string;
  payload?: Record<string, unknown>;
}

type GeneratedSessionDetail = components["schemas"]["SessionDetailResponse"];
type GeneratedCompareResult = components["schemas"]["CompareSessionResponse"];

export type SessionDetail = Omit<
  GeneratedSessionDetail,
  "summary" | "metrics" | "metric_gaps" | "metric_states" | "logs" | "alerts"
> & {
  summary: Record<string, unknown>;
  metrics: Record<string, MetricPoint[]>;
  metric_gaps: Record<string, MetricGap[]>;
  metric_states: Record<string, MetricCollectionState>;
  logs: LogEntry[];
  alerts: AlertEntry[];
};

export type CompareResult = Omit<GeneratedCompareResult, "diff"> & {
  diff: Record<string, Record<string, number | null>>;
};
