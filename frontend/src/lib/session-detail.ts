import type { AlertEntry, LogEntry, MetricPoint, SessionDetail } from "../api/types";
const MAX_LOG_EVENTS = 500;

export type SessionSocketEvent =
  | ({ type: "metric.state" } & {kind?: "state"; metric_ids:string[]; ts:string; elapsed_sec:number; state:"starting"|"collecting"|"switching"|"waiting_target"|"gap"|"unsupported"|"stopped"; reason?:string|null; source_epoch:number})
  | { type: "snapshot"; detail: SessionDetail }
  | { type: "session.event"; status: string; payload?: { pid?: number; [key: string]: unknown } }
  | ({ type: "metric.sample"; metric_name: string } & MetricPoint)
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

  if (event.type === "metric.state") {
    const states = { ...detail.metric_states };
    const gaps = { ...detail.metric_gaps };
    for (const id of event.metric_ids) {
      const previous = states[id];
      let entries = [...(gaps[id] ?? [])];
      if (event.state === "starting" && entries.some(gap => gap.end_ts === null)) {
        if (previous) states[id] = { ...previous, last_event_ts: event.ts };
        continue;
      }
      states[id] = {
        state: event.state,
        stream_name: id,
        first_sample_ts: previous?.first_sample_ts ?? null,
        last_sample_ts: previous?.last_sample_ts ?? null,
        last_event_ts: event.ts,
        message: event.state === "collecting" ? null : event.reason ?? null,
      };
      const opensGap = ["switching", "gap", "waiting_target", "unsupported"].includes(event.state);
      const reasonChanged = opensGap && entries.some(gap => gap.end_ts === null && gap.reason !== event.state);
      if (reasonChanged || event.state === "collecting" || event.state === "stopped") {
        entries = entries.map(gap => gap.end_ts === null ? { ...gap, end_ts: event.ts } : gap);
      }
      if (opensGap && !entries.some(gap => gap.end_ts === null)) {
        entries.push({
          start_ts: event.ts,
          end_ts: null,
          stream_name: id,
          reason: event.state,
          message: event.reason ?? null,
        });
      }
      gaps[id] = entries;
    }
    return { ...detail, metric_states: states, metric_gaps: gaps };
  }
  if (event.type === "metric.sample") {
    const nextMetrics = { ...metrics(detail) };
    const current = nextMetrics[event.metric_name] ?? [];
    const point: MetricPoint = {
      ts: event.ts,
      elapsed_sec: event.elapsed_sec,
      window_sec: event.window_sec,
      quality: event.quality,
      source_epoch: event.source_epoch,
      value: event.value,
      unit: event.unit,
      payload: event.payload ?? {},
    };
    const revision = event.payload?.window_revision;
    if (typeof revision === "number" && revision > 0) {
      const index = current.findIndex(sample => sample.ts === event.ts && sample.source_epoch === event.source_epoch);
      if (index < 0) return detail;
      const previousRevision = current[index].payload?.window_revision;
      if (typeof previousRevision === "number" && revision <= previousRevision) return detail;
      const series = [...current];
      series[index] = point;
      return { ...detail, metrics: { ...nextMetrics, [event.metric_name]: series } };
    }
    const series = [...current, point];
    nextMetrics[event.metric_name] = series;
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
