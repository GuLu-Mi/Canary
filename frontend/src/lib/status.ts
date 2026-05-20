export const STATUS_LABELS: Record<string, string> = {
  queued: "排队中",
  starting: "启动中",
  running: "采集中",
  stopping: "停止中",
  finished: "已完成",
  error: "失败",
};

export function statusLabel(status?: string | null): string {
  return status ? STATUS_LABELS[status] ?? status : "-";
}
