import { useMemo, useState } from "react";
import type { SessionDetail } from "../api/types";
import { buildChartSpecs, sessionDurationSeconds } from "../lib/chart";
import { MetricChart } from "./MetricChart";

const FULL_RANGE = { start: 0, end: 100 };
const PRIMARY = [
  "cpu_usage",
  "phys_footprint_mb",
  "app_fps",
  "app_network_kbps",
];
export function MetricChartGrid({ detail }: { detail: SessionDetail | null }) {
  const [ranges, setRanges] = useState<
    Record<string, { start: number; end: number }>
  >({});
  const [focus, setFocus] = useState<string | null>(null);
  const [expanded, setExpanded] = useState(false);
  const specs = useMemo(
    () => (detail ? buildChartSpecs(detail) : []),
    [detail],
  );
  const duration = detail ? sessionDurationSeconds(detail) : 1;
  if (!detail) return null;
  const primary = PRIMARY.flatMap((name) =>
    specs.filter((spec) => spec.metricName === name),
  );
  const extra = specs.filter((spec) => !PRIMARY.includes(spec.metricName));
  const visible = focus
    ? specs.filter((spec) => spec.metricName === focus)
    : expanded || !primary.length
      ? [...primary, ...extra]
      : primary;
  return (
    <div id="chart-grid" className="performance-tracks">
      <div className="timeline-head">
        <div>
          <h2>性能轨道</h2>
          <p>滚轮翻页 · Option / Alt + 滚轮缩放 · 拖动查看</p>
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
                    {spec.title}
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
          emptyText={
            detail.metric_states?.[spec.metricName]?.state === "unavailable"
              ? detail.metric_states[spec.metricName].message ||
                "设备未提供此指标的数据"
              : detail.metric_states?.[spec.metricName]?.state === "failed"
                ? "采样失败，请查看日志"
                : detail.live
                  ? "等待数据"
                  : "本次采集没有可用数据"
          }
        />
      ))}
      {!specs.length ? <div className="empty">正在等待采样数据…</div> : null}
      <div className="timeline-footer">
        <span>
          悬停查看实际样本；键盘 ← → 查看读数，Esc 返回最新。断线表示数据缺失。
        </span>
        {extra.length && !focus && primary.length ? (
          <button
            className="quiet-btn"
            onClick={() => setExpanded((value) => !value)}
            aria-expanded={expanded}
          >
            {expanded ? "收起扩展指标 −" : `扩展指标 · ${extra.length} +`}
          </button>
        ) : null}
      </div>
    </div>
  );
}
