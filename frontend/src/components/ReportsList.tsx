import type { SessionSummary } from "../api/types";
import { Link } from "react-router-dom";
import { formatDuration, parseTimestamp, formatTimestamp } from "../lib/format";
import { statusLabel } from "../lib/status";

export function ReportsList({
  sessions,
  onDeleteReport,
}: {
  sessions: SessionSummary[];
  onDeleteReport: (session: SessionSummary) => void;
}) {
  if (!sessions.length)
    return (
      <div id="reports-empty" className="empty">
        <p>还没有采集报告</p>
        <Link className="secondary-link" to="/">
          创建第一次采集
        </Link>
      </div>
    );
  const groups = new Map<string, SessionSummary[]>();
  [...sessions]
    .sort(
      (a, b) =>
        (parseTimestamp(b.started_at) ?? 0) -
        (parseTimestamp(a.started_at) ?? 0),
    )
    .forEach((session) => {
      const timestamp = parseTimestamp(session.started_at);
      const date =
        timestamp === null
          ? "日期未知"
          : formatTimestamp(session.started_at, "date");
      groups.set(date, [...(groups.get(date) ?? []), session]);
    });
  return (
    <div id="reports-list-page" className="archive-list">
      {[...groups].map(([date, entries]) => (
        <section className="date-group" key={date}>
          <h2>{date}</h2>
          <div>
            {entries.map((session) => {
              const started = parseTimestamp(session.started_at);
              const ended = parseTimestamp(session.ended_at);
              const duration =
                started !== null && ended !== null
                  ? formatDuration((ended - started) / 1000)
                  : "时长待定";
              const href = `/?session=${encodeURIComponent(session.id)}`;
              return (
                <article className="report-entry" key={session.id}>
                  <div>
                    <Link className="session-open" to={href}>
                      {session.session_name || "未命名采集"}
                    </Link>
                    <div className="session-meta">
                      {started !== null ? (
                        <span>
                          {formatTimestamp(session.started_at, "time")}
                        </span>
                      ) : null}
                      <span>
                        {session.app_name || session.app_id || "设备级采集"}
                      </span>
                      <span>{duration}</span>
                      <span>{session.sample_count ?? 0} 个采样点</span>
                      <span
                        className={session.status === "error" ? "error" : ""}
                      >
                        {statusLabel(session.status)}
                      </span>
                    </div>
                    <p className="session-device">
                      {session.device_name || session.device_id} · {session.platform === "android" ? "Android" : "iOS"} {session.os_version}
                    </p>
                  </div>
                  <div className="report-entry-actions">
                    <Link className="report-view-link" to={href}>
                      查看详情
                    </Link>
                    <button
                      className="quiet-btn report-delete-btn"
                      type="button"
                      onClick={() => onDeleteReport(session)}
                    >
                      删除
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        </section>
      ))}
    </div>
  );
}
