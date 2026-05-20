import type { SessionDetail } from "../api/types";
import { formatSummary } from "../lib/format";
import { statusLabel } from "../lib/status";

type MetricSummary = {
  avg?: unknown;
  max?: unknown;
};

function metricSummary(detail: SessionDetail, metricName: string): MetricSummary {
  const value = detail.summary?.[metricName];
  return value && typeof value === "object" ? (value as MetricSummary) : {};
}

function SummaryCard({
  label,
  value,
  sub,
  valueClass = "",
  subClass = "",
}: {
  label: string;
  value: string | number;
  sub: string | number;
  valueClass?: string;
  subClass?: string;
}) {
  return (
    <div className="summary-card">
      <div className="label has-tooltip" data-tooltip={label}>
        <span className="summary-card-text">{label}</span>
      </div>
      <div className={`value${valueClass ? ` ${valueClass}` : ""} has-tooltip`} data-tooltip={String(value)}>
        <span className="summary-card-text">{value}</span>
      </div>
      <div className={`sub${subClass ? ` ${subClass}` : ""} has-tooltip`} data-tooltip={String(sub)}>
        <span className="summary-card-text">{sub}</span>
      </div>
    </div>
  );
}

export function SummaryGrid({ detail, defaultNodeName }: { detail: SessionDetail | null; defaultNodeName: string }) {
  if (!detail) return <div id="session-summary" className="summary-grid" />;

  const session = detail.session;
  const cpu = metricSummary(detail, "cpu_usage");
  const memory = metricSummary(detail, "phys_footprint_mb");
  const network = metricSummary(detail, "app_network_kbps");
  const fps = metricSummary(detail, "app_fps");
  const energy = metricSummary(detail, "app_energy_impact");
  const temp = metricSummary(detail, "battery_temp_c");
  const cumulativeEnergyPoints = (detail.metrics.app_energy_impact || []).filter((point) =>
    Number.isFinite(Number(point.value)),
  );
  const cumulativeEnergyValue = cumulativeEnergyPoints.length
    ? Number(cumulativeEnergyPoints[cumulativeEnergyPoints.length - 1].value)
    : null;
  const showCumulativeEnergy = ["finished", "error"].includes(session.status);

  return (
    <div id="session-summary" className="summary-grid">
      <SummaryCard label="状态" value={statusLabel(session.status)} sub={session.bundle_id || "仅设备级采集"} />
      <SummaryCard label="PID" value={session.pid || "-"} sub={`${session.node_name || defaultNodeName || "-"} · ${session.device_udid}`} />
      <SummaryCard label="CPU 平均值" value={formatSummary(cpu.avg, "%")} sub={`峰值 ${formatSummary(cpu.max, "%")}`} />
      <SummaryCard label="物理内存均值" value={formatSummary(memory.avg, "MB")} sub={`峰值 ${formatSummary(memory.max, "MB")}`} />
      <SummaryCard label="网络均值" value={formatSummary(network.avg, "KB/s")} sub={`峰值 ${formatSummary(network.max, "KB/s")}`} />
      <SummaryCard label="屏幕帧率" value={formatSummary(fps.avg, "FPS")} sub={`峰值 ${formatSummary(fps.max, "FPS")}`} />
      <SummaryCard
        label="应用累计耗电"
        value={showCumulativeEnergy ? formatSummary(cumulativeEnergyValue ?? energy.max, "分") : "-"}
        sub={showCumulativeEnergy ? "累计总量" : "等待结束"}
      />
      <SummaryCard label="电池温度" value={formatSummary(temp.avg, "℃")} sub={`峰值 ${formatSummary(temp.max, "℃")}`} />
    </div>
  );
}

export function CompareSummaryGrid({
  result,
}: {
  result: {
    left?: { id?: string; session_name?: string; status?: string; bundle_id?: string | null; sample_count?: number; node_name?: string | null; device_udid?: string };
    right?: { id?: string; session_name?: string; status?: string; bundle_id?: string | null; sample_count?: number; node_name?: string | null; device_udid?: string };
  };
}) {
  const left = result.left ?? {};
  const right = result.right ?? {};
  const sessionMeta = (session: typeof left) =>
    session.id ? `${statusLabel(session.status)} · ${session.bundle_id || "仅设备级采集"}` : "请选择会话";
  const sessionTitle = (session: typeof left) => session.session_name || session.id || "-";

  return (
    <div id="compare-summary" className="summary-grid">
      <SummaryCard label="左侧会话" value={sessionTitle(left)} sub={sessionMeta(left)} valueClass="is-wrap" subClass="is-wrap" />
      <SummaryCard label="右侧会话" value={sessionTitle(right)} sub={sessionMeta(right)} valueClass="is-wrap" subClass="is-wrap" />
      <SummaryCard label="左侧采样点" value={left.sample_count || 0} sub={`${left.node_name || "-"} · ${left.device_udid || "-"}`} />
      <SummaryCard label="右侧采样点" value={right.sample_count || 0} sub={`${right.node_name || "-"} · ${right.device_udid || "-"}`} />
    </div>
  );
}
