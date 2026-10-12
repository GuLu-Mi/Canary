import { useMemo, useState } from "react";
import type { SessionDetail } from "../api/types";
import { buildChartSpecs, sessionDurationSeconds } from "../lib/chart";
import { metricStatusText } from "../lib/status";
import { MetricChart } from "./MetricChart";

const FULL_RANGE = { start: 0, end: 100 };

function emptyMetricText(detail: SessionDetail, metricName: string): string {
  return metricStatusText(detail.metric_states?.[metricName], metricName)
    ?? (detail.live ? "等待数据" : "本次采集没有可用数据");
}

export function MetricChartGrid({ detail }: { detail: SessionDetail | null }) {
  const [ranges, setRanges] = useState<
    Record<string, { start: number; end: number }>
  >({});
  const [focus, setFocus] = useState<string | null>(null);
  const specs = useMemo(
    () => (detail ? buildChartSpecs(detail) : []),
    [detail],
  );
  const duration = detail ? sessionDurationSeconds(detail) : 1;
  if (!detail) return null;
  const visible = focus
    ? specs.filter((spec) => spec.metricName === focus)
    : specs;
  return (
    <div id="chart-grid" className="performance-tracks">
      <div className="timeline-head">
        <div>
          <h2>性能轨道</h2>
          <p>纵向滚轮翻页 · 横滑 / Shift + 滚轮平移 · Option / Alt + 滚轮缩放</p>
        </div>
        <div className="track-tools">
          <label className="track-view-select">
            <span>视图</span>
            <span className="track-view-control">
              <select
                aria-label="图表视图"
                value={focus ?? ""}
                onChange={(event) => setFocus(event.target.value || null)}
              >
                <option value="">多轨总览</option>
                {specs.map((spec) => (
                  <option key={spec.metricName} value={spec.metricName}>
                    {spec.selectionTitle ?? spec.title}
                  </option>
                ))}
              </select>
              <svg
                viewBox="0 0 20 20"
                width="16"
                height="16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                aria-hidden="true"
              >
                <path d="m5 7.5 5 5 5-5" />
              </svg>
            </span>
          </label>
        </div>
      </div>
      {visible.map((spec) => (
        <MetricChart
          key={spec.metricName}
          detail={detail}
          spec={spec}
          duration={duration}
          viewRange={ranges[spec.metricName] ?? FULL_RANGE}
          onViewRangeChange={(next) =>
            setRanges((current) => {
              const previous = current[spec.metricName] ?? FULL_RANGE;
              return previous.start === next.start && previous.end === next.end
                ? current
                : { ...current, [spec.metricName]: next };
            })
          }
          focused={focus === spec.metricName}
          onFocus={() =>
            setFocus((current) =>
              current === spec.metricName ? null : spec.metricName,
            )
          }
          emptyText={emptyMetricText(detail, spec.metricName)}
        />
      ))}
      {!specs.length ? <div className="empty">正在等待采样数据…</div> : null}
      <div className="timeline-footer">
        <span>
          拖动图表或下方时间滑块平移；← → 查看读数，Shift + ← → 平移，+ / − 缩放，0 查看全程，Esc 返回最新。断线表示数据缺失。
        </span>
      </div>
    </div>
  );
}
