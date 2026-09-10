import type { CompareResult, SessionSummary } from "../api/types";
import { formatSummary } from "../lib/format";
import {
  CHART_DEFINITIONS,
  isHiddenMetric,
  prettyMetricName,
} from "../lib/metrics";
import { statusLabel } from "../lib/status";

export function CompareConfigPanel({
  sessions,
  left,
  right,
  locked,
  onLeftChange,
  onRightChange,
  onCompare,
}: {
  sessions: SessionSummary[];
  left: string;
  right: string;
  locked: boolean;
  onLeftChange: (value: string) => void;
  onRightChange: (value: string) => void;
  onCompare: () => void;
}) {
  const completed = sessions.filter(
    (session) => session.status === "finished" || session.status === "error",
  );
  return (
    <form
      id="compare-tab-panel"
      className="compare-config"
      onSubmit={(event) => {
        event.preventDefault();
        onCompare();
      }}
    >
      <div className="compare-sides">
        {[
          {
            letter: "A",
            label: "基准会话",
            value: left,
            id: "compare-left",
            change: onLeftChange,
          },
          {
            letter: "B",
            label: "对照会话",
            value: right,
            id: "compare-right",
            change: onRightChange,
          },
        ].map((side) => (
          <label className="compare-side" key={side.letter}>
            <span className="eyebrow">
              {side.letter} / {side.label}
            </span>
            <select
              id={side.id}
              value={side.value}
              disabled={locked}
              onChange={(event) => side.change(event.target.value)}
            >
              <option value="">选择已结束会话</option>
              {completed.map((session) => (
                <option key={session.id} value={session.id}>
                  {session.session_name} · {session.started_at} (
                  {statusLabel(session.status)})
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <div className="compare-actions">
        <span className="muted">平均值与峰值差异按 B − A 计算</span>
        <button
          id="compare-btn"
          type="submit"
          className="primary-btn"
          disabled={locked}
        >
          对比
        </button>
      </div>
    </form>
  );
}

const finite = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value);
function delta(value: unknown, unit: string) {
  return `${finite(value) && value > 0 ? "+" : ""}${formatSummary(value, unit)}`;
}
export function CompareDetail({
  result,
  emptyMessage,
}: {
  result: CompareResult | null;
  emptyMessage?: string;
}) {
  if (emptyMessage || !result)
    return (
      <div id="compare-result" className="empty" role="status">
        {emptyMessage || "选择两次已结束的采集，查看各项指标变化。"}
      </div>
    );
  const order = ["cpu_usage", "phys_footprint_mb", "app_fps", "app_network_kbps", "resident_size_mb", "app_energy_impact", "battery_temp_c"];
  const rank = (name: string) => order.includes(name) ? order.indexOf(name) : order.length;
  const metrics = Object.entries(result.diff || {})
    .filter(([name]) => !isHiddenMetric(name))
    .sort(([left], [right]) => rank(left) - rank(right));
  return (
    <div id="compare-result" className="comparison">
      {!metrics.length ? (
        <div className="empty">没有可比较的指标</div>
      ) : (
        metrics.map(([name, item]) => {
          const unit = CHART_DEFINITIONS[name]?.unit || "";
          const deltaUnit = name === "cpu_usage" ? " 个百分点" : unit;
          const extent = Math.max(
            Math.abs(finite(item.left_avg) ? item.left_avg : 0),
            Math.abs(finite(item.right_avg) ? item.right_avg : 0),
            1,
          );
          return (
            <section className="compare-metric" key={name}>
              <div className="compare-metric-heading">
                <h2>{prettyMetricName(name)}</h2>
                <span>
                  平均差异 <strong>{delta(item.avg_delta, deltaUnit)}</strong>
                </span>
              </div>
              <div className="paired-bars">
                {[
                  { label: "A", value: item.left_avg },
                  { label: "B", value: item.right_avg },
                ].map((side) => (
                  <div className="paired-row" key={side.label}>
                    <span>{side.label}</span>
                    <div className="bar-lane">
                      {finite(side.value) ? (
                        <span
                          className={`compare-bar bar-${side.label.toLowerCase()}`}
                          style={{
                            width: `${(Math.abs(side.value) / extent) * 100}%`,
                          }}
                        />
                      ) : (
                        <span className="muted">无采样数据</span>
                      )}
                    </div>
                    <strong>{formatSummary(side.value, unit)}</strong>
                  </div>
                ))}
              </div>
              <p className="compare-peak">
                峰值差异 <span>{delta(item.max_delta, deltaUnit)}</span>
              </p>
            </section>
          );
        })
      )}
    </div>
  );
}
