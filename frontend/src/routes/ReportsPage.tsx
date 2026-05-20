import { useCallback, useState } from "react";
import type { SessionSummary } from "../api/types";
import { AppShell } from "../components/AppShell";
import { DeleteReportDialog } from "../components/DeleteReportDialog";
import { ReportsList } from "../components/ReportsList";
import { useReportSessions } from "../hooks/useReportSessions";
import { useDeleteSession } from "../hooks/useSessions";

export default function ReportsPage() {
  const sessionsQuery = useReportSessions();
  const deleteSession = useDeleteSession();
  const [pendingDelete, setPendingDelete] = useState<SessionSummary | null>(null);
  const sessions = sessionsQuery.data ?? [];

  const openReport = useCallback((url: string) => {
    window.open(url, "_blank", "noopener");
  }, []);

  const confirmDelete = useCallback(async () => {
    if (!pendingDelete) return;
    await deleteSession.mutateAsync(pendingDelete.id);
    setPendingDelete(null);
    await sessionsQuery.refetch();
  }, [deleteSession, pendingDelete, sessionsQuery]);

  return (
    <AppShell>
      <header className="hero reports-hero">
        <div className="reports-hero-side">
          <a className="secondary-link reports-back-link" href="/">
            返回首页
          </a>
        </div>
        <div className="reports-hero-copy">
          <p className="eyebrow">All Reports</p>
          <h1>全部采集报告</h1>
          <p className="subtitle">查看历史会话列表，点击任意报告可直接进入该报告详情页。</p>
        </div>
        <div className="reports-hero-side reports-hero-side-placeholder" aria-hidden="true">
          <span className="secondary-link reports-back-link">返回首页</span>
        </div>
      </header>

      <main className="layout single-column">
        <section className="panel">
          <div className="panel-head">
            <h2>报告列表</h2>
            <span id="reports-count" className="reports-count">
              共 {sessions.length} 条
            </span>
          </div>

          {sessionsQuery.isLoading ? <div className="empty">加载中...</div> : null}
          {sessionsQuery.isError ? <div className="empty">报告列表加载失败</div> : null}
          {!sessionsQuery.isLoading && !sessionsQuery.isError ? (
            <ReportsList sessions={sessions} onOpenReport={openReport} onDeleteReport={setPendingDelete} />
          ) : null}
        </section>
      </main>

      <DeleteReportDialog
        session={pendingDelete}
        busy={deleteSession.isPending}
        onClose={() => setPendingDelete(null)}
        onConfirm={() => {
          void confirmDelete();
        }}
      />
    </AppShell>
  );
}
