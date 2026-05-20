import type { AlertEntry, LogEntry, MetricPoint, SessionDetail } from "../api/types";

const MAX_LIVE_POINTS_PER_METRIC = 5000;
const MAX_LOG_EVENTS = 500;

export type SessionSocketEvent =
  | { type: "snapshot"; detail: SessionDetail }
  | { type: "session.event"; status: string; payload?: { pid?: number; [key: string]: unknown } }
  | { type: "metric.sample"; metric_name: string; ts: string; value: number | null; unit?: string | null; payload?: Record<string, unknown> }
  | { type: "log.event"; ts: string; source: string; level: string; message: string; payload?: Record<string, unknown> }
  | { type: "alert.event"; ts: string; level: string; metric_name: string; message: string; payload?: Record<string, unknown> };

function metrics(detail: SessionDetail): Record<string, MetricPoint[]> {
  return detail.metrics ?? {};
}

function logs(detail: SessionDetail): LogEntry[] {
  return detail.logs ?? [];
}

function alerts(detail: SessionDetail): AlertEntry[] {
  return detail.alerts ?? [];
}

export function applySessionEvent(detail: SessionDetail, event: SessionSocketEvent): SessionDetail {
  if (event.type === "snapshot") {
    return event.detail;
  }

  if (event.type === "session.event") {
    if (event.status === "pid-changed") {
      return {
        ...detail,
        session: {
          ...detail.session,
          pid: typeof event.payload?.pid === "number" ? event.payload.pid : detail.session.pid,
        },
      };
    }

    if (event.status === "pid-lost") {
      return {
        ...detail,
        session: {
          ...detail.session,
          pid: null,
        },
      };
    }

    return {
      ...detail,
      session: {
        ...detail.session,
        status: event.status,
        pid: typeof event.payload?.pid === "number" ? event.payload.pid : detail.session.pid,
      },
    };
  }

  if (event.type === "metric.sample") {
    const nextMetrics = { ...metrics(detail) };
    const series = [
      ...(nextMetrics[event.metric_name] ?? []),
      {
        ts: event.ts,
        value: event.value,
        unit: event.unit,
        payload: event.payload ?? {},
      },
    ];
    nextMetrics[event.metric_name] =
      event.metric_name === "app_energy_impact" ? series : series.slice(-MAX_LIVE_POINTS_PER_METRIC);
    return { ...detail, metrics: nextMetrics };
  }

  if (event.type === "log.event") {
    return {
      ...detail,
      logs: [
        ...logs(detail),
        {
          ts: event.ts,
          source: event.source,
          level: event.level,
          message: event.message,
          payload: event.payload ?? {},
        },
      ].slice(-MAX_LOG_EVENTS),
    };
  }

  if (event.type === "alert.event") {
    return {
      ...detail,
      alerts: [
        ...alerts(detail),
        {
          ts: event.ts,
          level: event.level,
          metric_name: event.metric_name,
          message: event.message,
          payload: event.payload ?? {},
        },
      ],
    };
  }

  return detail;
}
