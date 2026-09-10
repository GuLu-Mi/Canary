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
  const [pendingDelete, setPendingDelete] = useState<SessionSummary | null>(
    null,
  );
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const sessions = sessionsQuery.data ?? [];
  const confirmDelete = useCallback(async () => {
    if (!pendingDelete || deleteSession.isPending) return;
    setDeleteError(null);
    try {
      await deleteSession.mutateAsync(pendingDelete.id);
      setPendingDelete(null);
      await sessionsQuery.refetch();
    } catch (error) {
      setDeleteError(
        error instanceof Error ? error.message : "删除失败，请重试",
      );
    }
  }, [deleteSession, pendingDelete, sessionsQuery]);
  return (
    <AppShell active="reports">
      <main className="studio-content archive-page">
        <div className="page-heading archive-heading">
          <div>
            <p className="eyebrow">YOUR SESSIONS</p>
            <h1>会话档案</h1>
            <p className="muted">每一次记录，都有迹可循。</p>
          </div>
          <span id="reports-count" className="muted">
            共 {sessions.length} 条
          </span>
        </div>
        {sessionsQuery.isLoading ? (
          <div className="empty">正在读取档案…</div>
        ) : null}
        {sessionsQuery.isError ? (
          <div className="empty" role="alert">
            报告列表加载失败{" "}
            <button
              className="secondary-btn"
              onClick={() => void sessionsQuery.refetch()}
            >
              重试
            </button>
          </div>
        ) : null}
        {sessionsQuery.isSuccess ? (
          <ReportsList
            sessions={sessions}
            onDeleteReport={(session) => {
              setDeleteError(null);
              setPendingDelete(session);
            }}
          />
        ) : null}
        <div className="archive-foot">
          <span>所有采集数据存储在本机</span>
          <span>CANARY STUDIO / LOCAL</span>
        </div>
      </main>
      <DeleteReportDialog
        session={pendingDelete}
        busy={deleteSession.isPending}
        error={deleteError}
        onClose={() => {
          if (!deleteSession.isPending) setPendingDelete(null);
        }}
        onConfirm={() => void confirmDelete()}
      />
    </AppShell>
  );
}
