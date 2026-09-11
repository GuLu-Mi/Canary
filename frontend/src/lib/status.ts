import type { MetricCollectionState } from "../api/types";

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

export function metricStatusText(state: MetricCollectionState | undefined, metricName: string): string | null {
  if (!state) return null;
  const labels: Record<string, string> = {
    failed: "采样失败，请查看日志",
    unsupported: "当前设备无法采集此指标",
    switching: "画面切换中",
    waiting_target: metricName.includes("fps") ? "当前画面暂未提供帧率" : "等待目标",
    gap: "采集中断，正在等待恢复",
    interrupted: "采集中断，正在等待恢复",
    starting: "正在准备采集",
    waiting: "正在准备采集",
  };
  // Recovered snapshots can still carry an older message. Only a current
  // non-collecting state may display its status message.
  return labels[state.state] ? state.message || labels[state.state] : null;
}
