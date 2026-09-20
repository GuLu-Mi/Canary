import type { SessionDetail } from "../api/types";
import { formatSummary } from "../lib/format";
import { isHiddenMetric, metricPresentation } from "../lib/metrics";
import { statusLabel } from "../lib/status";

function metricValue(value: unknown, unit: string): string {
  return typeof value === "number" && Number.isFinite(value)
    ? formatSummary(value, unit)
    : "—";
}

export function ReportSummary({ detail }: { detail: SessionDetail }) {
  const { session } = detail;
  const metrics = (detail.definitions ?? [])
    .filter((definition) => !isHiddenMetric(definition.metric_id))
    .map((definition) => ({
      definition,
      presentation: metricPresentation(definition.metric_id, definition),
    }))
    .sort((left, right) => left.presentation.order - right.presentation.order);

  return (
    <section className="report-summary" aria-label="报告总结">
      <dl className="report-summary-grid">
        <div className="report-summary-card">
          <dt>状态</dt>
          <dd className="report-summary-value">{statusLabel(session.status)}</dd>
          <dd className="report-summary-note">{session.app_id || session.app_name || "设备级采集"}</dd>
        </div>
        <div className="report-summary-card">
          <dt>PID</dt>
          <dd className="report-summary-value">{session.pid && session.pid > 0 ? session.pid : "—"}</dd>
          <dd className="report-summary-note">{session.device_name || session.device_id || "设备"}</dd>
        </div>
        {metrics.map(({ definition, presentation }) => {
          const stats = detail.summary[definition.metric_id] as { avg?: number; max?: number } | undefined;
          const cumulative = definition.aggregation === "cumulative";
          const title = cumulative || presentation.unit === "FPS" || presentation.unit === "°C"
            ? presentation.title
            : `${presentation.title}均值`;
          // The API provides time-weighted averages, or the final value for cumulative metrics.
          const value = metricValue(stats?.avg, presentation.unit);
          return (
            <div className="report-summary-card" key={definition.metric_id}>
              <dt>{title}</dt>
              <dd className="report-summary-value">{value}</dd>
              <dd className="report-summary-note">
                {value === "—" ? "暂无有效采样" : cumulative ? "累计总量" : `峰值 ${metricValue(stats?.max, presentation.unit)}`}
              </dd>
            </div>
          );
        })}
      </dl>
    </section>
  );
}
