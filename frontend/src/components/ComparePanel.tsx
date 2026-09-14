import type { CompareResult, SessionSummary } from "../api/types";
import { formatSummary, formatTimestamp } from "../lib/format";
import {
  isHiddenMetric,
  metricPresentation,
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
                  {session.session_name} · {formatTimestamp(session.started_at)} (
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
  const presentationFor = (name: string) => metricPresentation(name,
    result.leftDefinitions?.find(def => def.metric_id === name) ?? result.rightDefinitions?.find(def => def.metric_id === name));
  const metrics = Object.entries(result.diff || {})
    .filter(([name]) => !isHiddenMetric(name))
    .sort(([left], [right]) => presentationFor(left).order - presentationFor(right).order);
  return (
    <div id="compare-result" className="comparison">
      {!metrics.length ? (
        <div className="empty">没有可比较的指标</div>
      ) : (
        metrics.map(([name, item]) => {
          const presentation = presentationFor(name);
          const leftDefinition = result.leftDefinitions?.find(def => def.metric_id === name);
          const rightDefinition = result.rightDefinitions?.find(def => def.metric_id === name);
          const leftPresentation = metricPresentation(name, leftDefinition ?? rightDefinition);
          const rightPresentation = metricPresentation(name, rightDefinition ?? leftDefinition);
          const title = leftDefinition && rightDefinition && leftPresentation.context !== rightPresentation.context
            ? `${presentation.title}（A：${leftPresentation.context}；B：${rightPresentation.context}）`
            : presentation.selectionTitle;
          const unit = presentation.unit;
          const comparable = item.comparable === true;
          const deltaUnit = name === "cpu_usage" || name === "android_cpu_usage" ? " 个百分点" : unit;
          const extent = Math.max(
            Math.abs(finite(item.left_avg) ? item.left_avg : 0),
            Math.abs(finite(item.right_avg) ? item.right_avg : 0),
            1,
          );
          return (
            <section className="compare-metric" key={name}>
              <div className="compare-metric-heading">
                <h2>{title}</h2>
                <span>
                  {comparable ? <>平均差异 <strong>{delta(item.avg_delta, deltaUnit)}</strong></> : <strong>口径不同，分别查看</strong>}
                </span>
              </div>
              <div className="paired-bars">
                {[
                  { label: "A", value: item.left_avg, unit: leftPresentation.unit },
                  { label: "B", value: item.right_avg, unit: rightPresentation.unit },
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
                    <strong>{formatSummary(side.value, side.unit)}</strong>
                  </div>
                ))}
              </div>
              <p className="compare-peak">
                {comparable ? <>峰值差异 <span>{delta(item.max_delta, deltaUnit)}</span></> : item.reason || "来源、平台或采集范围不同"}
              </p>
            </section>
          );
        })
      )}
    </div>
  );
}
