import { formatTimestamp } from "../lib/format";
import type { SessionDetail } from "../api/types";

export function AlertsPanel({ detail }: { detail: SessionDetail | null }) {
  const alerts = detail?.alerts ?? [];
  return (
    <div id="alerts" className="event-list">
      {detail && !alerts.length ? <div className="empty">没有告警</div> : null}
      {alerts.map((alert, index) => (
        <div className="detail-item" key={`${formatTimestamp(alert.ts)}-${alert.metric_name}-${index}`}>
          <div className="title">{alert.metric_name}</div>
          <div className="meta">{formatTimestamp(alert.ts)}</div>
          <div className="meta">{alert.message}</div>
        </div>
      ))}
    </div>
  );
}
