import type { SessionDetail } from "../api/types";
import { buildChartSpecs } from "../lib/chart";
import { MetricChart } from "./MetricChart";

function waitingReason(detail: SessionDetail, metricName: string): string {
  const platformMessages = detail.logs
    .slice(-40)
    .filter((log) => log.source === "platform")
    .map((log) => String(log.message || ""));
  if (
    ["cpu_usage", "phys_footprint_mb", "resident_size_mb"].includes(metricName) &&
    platformMessages.some((message) => message.includes("sysmon stream ended unexpectedly"))
  ) {
    return "sysmon 采样流已中断，请查看日志";
  }
  if (metricName === "app_network_kbps" && platformMessages.some((message) => message.includes("network stream ended unexpectedly"))) {
    return "network 采样流已中断，请查看日志";
  }
  if (metricName === "app_fps" && platformMessages.some((message) => message.includes("graphics stream ended unexpectedly"))) {
    return "graphics 采样流已中断，请查看日志";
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
