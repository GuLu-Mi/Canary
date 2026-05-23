import type { SessionDetail } from "../api/types";
import { buildChartSpecs } from "../lib/chart";
import { MetricChart } from "./MetricChart";

function waitingReason(detail: SessionDetail, metricName: string): string {
  const state = detail.metric_states?.[metricName]?.state;
  if (state === "failed") {
    return "采样失败，请查看日志";
  }
  return "等待数据";
}

export function MetricChartGrid({ detail }: { detail: SessionDetail | null }) {
  const specs = detail ? buildChartSpecs(detail) : [];

  return (
    <div id="chart-grid" className="chart-grid">
      {!detail ? null : specs.length ? (
        specs.map((spec) => <MetricChart key={spec.metricName} detail={detail} spec={spec} emptyText={waitingReason(detail, spec.metricName)} />)
      ) : (
        <div className="empty">会话启动后，这里会显示实时曲线</div>
      )}
    </div>
  );
}
