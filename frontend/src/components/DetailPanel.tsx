import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { SessionDetail } from "../api/types";
import { formatDuration, parseTimestamp, formatTimestamp } from "../lib/format";
import { InitialTargetDetails } from "./InitialTargetDetails";
import { ReportExportMenu } from "./ReportExportMenu";
import { ReportSummary } from "./ReportSummary";
import { statusLabel } from "../lib/status";
import { AlertsPanel } from "./AlertsPanel";
import { LogsPanel } from "./LogsPanel";
import { MetricChartGrid } from "./MetricChartGrid";
import type { SessionActionMode } from "./SessionForm";

export type DetailMode = "home" | "session" | "compare";

export function DetailPanel({
  detail,
  collectionLocked,
  onBackHome,
  actionMode,
  onAction,
  deviceName,
}: {
  detail: SessionDetail | null;
  collectionLocked: boolean;
  onBackHome: () => void;
  actionMode: SessionActionMode;
  onAction: () => void;
  deviceName?: string;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!detail?.live) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [detail?.live]);
  if (!detail)
    return (
      <div className="empty" role="status">
        正在读取会话…
        {!collectionLocked ? (
          <button className="secondary-btn" onClick={onBackHome}>
            返回采集
          </button>
        ) : null}
      </div>
    );
  const { session } = detail;
  const started = parseTimestamp(session.started_at);
  const ended = parseTimestamp(session.ended_at);
  const elapsed =
    started !== null ? Math.max(0, ((ended ?? now) - started) / 1000) : 0;
  return (
    <section id="session-detail-view" className="detail-page">
      {!collectionLocked && actionMode === "start" ? (
        <div className="detail-navigation">
          <Link className="back-link" to="/reports">
            <span aria-hidden="true">←</span> 返回会话档案
          </Link>
          <ReportExportMenu key={session.id} sessionId={session.id} />
        </div>
      ) : null}
      <div className="page-heading">
        <p className="eyebrow">
          {detail.live ? "LIVE SESSION" : "SESSION RECORD"}
        </p>
        <div className="title-row">
          <h1>{session.session_name || "未命名采集"}</h1>
          <span
            className={`session-status ${session.status === "error" ? "error" : ""}`}
          >
            <span className="dot" />
            {statusLabel(session.status)}
          </span>
        </div>
        <p className="muted">
          {session.app_name || session.app_id || "设备级采集"}{" "}
          <span className="separator">/</span>{" "}
          {session.started_at ? formatTimestamp(session.started_at) : "正在准备"}{" "}
          <span className="separator">/</span> {session.sample_count ?? 0}{" "}
          个采样点
        </p>
      </div>
      {session.error_message ? (
        <p className="inline-error" role="alert">
          {session.error_message}
        </p>
      ) : null}
      {!detail.live && !collectionLocked && actionMode === "start" ? (
        <ReportSummary detail={detail} />
      ) : null}
      <MetricChartGrid key={session.id} detail={detail} />
      <div
        className={`transport${actionMode === "start" ? " record-meta" : ""}`}
      >
        <div className="source-info">
          <span className="device-symbol" aria-hidden="true">
            ▯
          </span>
          <div>
            <strong>{session.device_name || deviceName || "设备"}</strong>
            <p className="muted">{session.platform === "android" ? "Android" : "iOS"} {session.os_version}</p>
          </div>
        </div>
        <div className="elapsed">
          <strong>{formatDuration(elapsed)}</strong>
          <span>{detail.live ? "已采集" : "采集时长"}</span>
        </div>
        {actionMode !== "start" ? (
          <button
            id="session-action-btn"
            className="danger-btn stop-button"
            type="button"
            disabled={actionMode === "stopping"}
            onClick={onAction}
          >
            <span className="stop-square" />
            {actionMode === "stopping" ? "停止中…" : "停止采集"}
          </button>
        ) : null}
      </div>
      <InitialTargetDetails session={session} />
      {detail.memory_breakdown ? <details className="session-events"><summary>系统内存分类（最近样本）</summary><p>{formatTimestamp(detail.memory_breakdown.ts)}</p><table><thead><tr><th>分类</th><th>指标</th><th>MiB</th></tr></thead><tbody>{Object.entries((detail.memory_breakdown.values ?? {}) as Record<string,Record<string,number|null>>).flatMap(([category,values])=>Object.entries(values).map(([name,value])=><tr key={`${category}-${name}`}><td>{category}</td><td>{name}</td><td>{value === null ? "—" : value.toFixed(2)}</td></tr>))}</tbody></table></details> : null}
      <details className="session-events">
        <summary>
          会话事件{" "}
          <span>
            {detail.alerts.length} 条告警 · {detail.logs.length} 条日志
          </span>
        </summary>
        <div className="events-content">
          <section>
            <h2>告警</h2>
            <AlertsPanel detail={detail} />
          </section>
          <section>
            <h2>日志</h2>
            <LogsPanel detail={detail} />
          </section>
        </div>
      </details>
    </section>
  );
}
