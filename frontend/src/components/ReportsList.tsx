import type { KeyboardEvent } from "react";
import type { SessionSummary } from "../api/types";
import { reportUrl } from "../lib/report-url";
import { statusLabel } from "../lib/status";

export function ReportsList({
  sessions,
  onOpenReport,
  onDeleteReport,
}: {
  sessions: SessionSummary[];
  onOpenReport: (url: string) => void;
  onDeleteReport: (session: SessionSummary) => void;
}) {
  if (!sessions.length) {
    return <div id="reports-empty" className="empty">还没有采集报告，先回首页启动一个实时采集任务</div>;
  }

  return (
    <div id="reports-list-page" className="report-list-page">
      {sessions.map((session) => {
        const url = reportUrl(session.id);
        const handleKeyDown = (event: KeyboardEvent<HTMLElement>) => {
          if (event.target !== event.currentTarget) return;
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            onOpenReport(url);
          }
        };

        return (
          <article
            key={session.id}
            className="session-card report-entry"
            tabIndex={0}
            role="link"
            onClick={() => onOpenReport(url)}
            onKeyDown={handleKeyDown}
          >
            <div className="title">{session.session_name}</div>
            <div className="meta">
              {session.node_name ? `${session.node_name} · ` : ""}
              {session.device_udid} · {session.bundle_id || "仅设备级采集"}
            </div>
            <div className="meta report-entry-meta">
              <span className="status-pill">{statusLabel(session.status)}</span>
              <span>采样点: {session.sample_count || 0}</span>
              <span>开始: {session.started_at || "-"}</span>
              <span>结束: {session.ended_at || "-"}</span>
            </div>
            <div className="report-entry-actions">
              <a
                className="secondary-link report-entry-action report-view-link"
                href={url}
                target="_blank"
                rel="noopener noreferrer"
                onClick={(event) => event.stopPropagation()}
              >
                查看详情
              </a>
              <button
                type="button"
                className="danger-btn report-entry-action report-delete-btn"
                onClick={(event) => {
                  event.preventDefault();
                  event.stopPropagation();
                  onDeleteReport(session);
                }}
              >
                删除
              </button>
            </div>
          </article>
        );
      })}
    </div>
  );
}
