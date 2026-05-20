import type { SessionDetail } from "../api/types";

export function LogsPanel({ detail }: { detail: SessionDetail | null }) {
  const logs = (detail?.logs ?? []).slice(-200);
  return (
    <div id="logs" className="log-console">
      {detail && !logs.length ? <div className="empty">暂无日志</div> : null}
      {logs.map((log, index) => (
        <div className="log-line" key={`${log.ts}-${log.source}-${index}`}>
          {log.ts} [{log.source}] {log.message}
        </div>
      ))}
    </div>
  );
}
