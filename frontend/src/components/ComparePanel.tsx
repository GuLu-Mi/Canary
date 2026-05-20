import type { CompareResult, SessionSummary } from "../api/types";
import { formatSummary } from "../lib/format";
import { CHART_DEFINITIONS, isHiddenMetric, prettyMetricName } from "../lib/metrics";
import { statusLabel } from "../lib/status";
import { CompareSummaryGrid } from "./SummaryGrid";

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
  const completed = sessions.filter((session) => session.status === "finished" || session.status === "error");
  const lockAttrs = locked ? { "data-collection-locked": "true", "aria-disabled": true } : {};
  const lockedClass = locked ? " interaction-locked" : "";

  return (
    <div id="compare-tab-panel" className="home-tab-panel">
      <div className="compare-config">
        <p className="compare-helper">选择两个已结束会话，点击对比后在右侧查看对比详情。</p>
        <label className={lockedClass} {...lockAttrs}>
          <span>左侧会话</span>
          <select id="compare-left" value={left} onChange={(event) => onLeftChange(event.target.value)}>
            <option value="">选择会话</option>
            {completed.map((session) => (
              <option key={session.id} value={session.id}>
                {session.session_name} ({statusLabel(session.status)})
              </option>
            ))}
          </select>
        </label>
        <label className={lockedClass} {...lockAttrs}>
          <span>右侧会话</span>
          <select id="compare-right" value={right} onChange={(event) => onRightChange(event.target.value)}>
            <option value="">选择会话</option>
            {completed.map((session) => (
              <option key={session.id} value={session.id}>
                {session.session_name} ({statusLabel(session.status)})
              </option>
            ))}
          </select>
        </label>
        <div className="form-actions compare-actions">
          <button id="compare-btn" type="button" className={`secondary-btn${lockedClass}`} onClick={onCompare} {...lockAttrs}>
            对比
          </button>
        </div>
      </div>
    </div>
  );
}

export function CompareDetail({ result, emptyMessage }: { result: CompareResult | null; emptyMessage?: string }) {
  if (!result) {
    return (
      <>
        <div id="compare-summary" className="summary-grid" />
        <div id="compare-result" className="compare-result compare-result-detail" />
      </>
    );
  }

  const metrics = Object.entries(result.diff || {}).filter(([metricName]) => !isHiddenMetric(metricName));

  return (
    <>
      <CompareSummaryGrid result={{ left: result.left ?? undefined, right: result.right ?? undefined }} />
      <div id="compare-result" className="compare-result compare-result-detail">
        {emptyMessage ? <div className="empty">{emptyMessage}</div> : null}
        {!emptyMessage && !metrics.length ? <div className="empty">没有可比较的指标</div> : null}
        {!emptyMessage
          ? metrics.map(([metricName, item]) => {
              const unit = CHART_DEFINITIONS[metricName]?.unit || "";
              return (
                <div className="compare-item" key={metricName}>
                  <div className="title">{prettyMetricName(metricName)}</div>
                  <div className="meta">左侧平均值: {formatSummary(item.left_avg, unit)}</div>
                  <div className="meta">右侧平均值: {formatSummary(item.right_avg, unit)}</div>
                  <div className="meta">平均值差异（右 - 左）: {formatSummary(item.avg_delta, unit)}</div>
                  <div className="meta">峰值差异（右 - 左）: {formatSummary(item.max_delta, unit)}</div>
                </div>
              );
            })
          : null}
      </div>
    </>
  );
}
