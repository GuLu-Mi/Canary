import type { components } from "./schema";

export type AppInfo = components["schemas"]["AppInfo"];
export type DashboardState = components["schemas"]["DashboardState"];
export type DeviceInfo = components["schemas"]["DeviceInfo"];
export type SessionSummary = components["schemas"]["SessionSummary"];
export type SessionCreateRequest = components["schemas"]["SessionCreateRequest"];
export type CollectorNodeHeartbeat = components["schemas"]["CollectorNodeHeartbeat"];

export interface MetricPoint {
  ts: string;
  value: number | null;
  unit?: string | null;
  payload?: Record<string, unknown>;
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

export type SessionDetail = Omit<GeneratedSessionDetail, "summary" | "metrics" | "logs" | "alerts"> & {
  summary: Record<string, unknown>;
  metrics: Record<string, MetricPoint[]>;
  logs: LogEntry[];
  alerts: AlertEntry[];
};

export type CompareResult = Omit<GeneratedCompareResult, "diff"> & {
  diff: Record<string, Record<string, number | null>>;
};
