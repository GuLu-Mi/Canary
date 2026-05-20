import type { SessionSummary } from "../api/types";
import { statusLabel } from "../lib/status";

export function SessionList({
  sessions,
  currentSessionId,
  defaultNodeName,
  locked,
  onSelect,
}: {
  sessions: SessionSummary[];
  currentSessionId: string | null;
  defaultNodeName: string;
  locked: boolean;
  onSelect: (sessionId: string) => void;
}) {
  const lockAttrs = locked ? { "data-collection-locked": "true", "aria-disabled": true } : {};
  const recentSessions = sessions.slice(0, 10);

  return (
    <div id="sessions-tab-panel" className="home-tab-panel">
      <div id="session-list" className="session-list">
        {!recentSessions.length ? (
          <div className="empty">还没有采集报告，先启动一个实时采集任务</div>
        ) : (
          recentSessions.map((session) => (
            <article
              key={session.id}
              className={`session-card${session.id === currentSessionId ? " is-active" : ""}${locked ? " interaction-locked" : ""}`}
              data-session-id={session.id}
              tabIndex={0}
              onClick={() => onSelect(session.id)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelect(session.id);
                }
              }}
              {...lockAttrs}
            >
              <div className="title">{session.session_name}</div>
              <div className="meta">
                {session.node_name || defaultNodeName || "-"} · {session.device_udid} · {session.bundle_id || "仅设备级采集"}
              </div>
              <div className="meta">
                <span className="status-pill">{statusLabel(session.status)}</span>
                {session.status === "running" ? null : <span>采样点: {session.sample_count || 0}</span>}
              </div>
            </article>
          ))
        )}
      </div>
      <div className="session-list-actions">
        <a className={`secondary-link${locked ? " interaction-locked" : ""}`} href="/reports" {...lockAttrs}>
          查看更多
        </a>
      </div>
    </div>
  );
}
