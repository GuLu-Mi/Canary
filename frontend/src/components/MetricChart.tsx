import { useCallback, useMemo } from "react";
import type { SessionDetail } from "../api/types";
import { buildMetricChartOption, buildRenderChartData, pickLabelStep, type ChartSpec } from "../lib/chart";
import { EChart } from "./EChart";

export function MetricChart({ detail, spec, emptyText }: { detail: SessionDetail; spec: ChartSpec; emptyText: string }) {
  const chart = buildRenderChartData(detail, spec, emptyText);
  const option = useMemo(() => buildMetricChartOption(detail, spec), [detail, spec]);
  const interrupted = detail.metric_states?.[spec.metricName]?.state === "interrupted";

  // dataZoom 缩放后，根据当前可见区间秒数重算 X 轴标签步长
  const onVisibleRangeChange = useCallback(
    (visibleDurationSec: number) => ({ xAxis: { interval: pickLabelStep(visibleDurationSec) } }),
    [],
  );

  if (!chart.hasData) {
    return (
      <div className="chart-card">
        <div className="title">{chart.title}</div>
        <div className="empty">{chart.emptyText}</div>
      </div>
    );
  }

  return (
    <div className="chart-card">
      <div className="chart-card-head">
        <div className="title">{chart.title}</div>
        <div className="chart-meta">
          {interrupted ? <span className="chart-state-hint">采样中断</span> : null}
          {chart.summaryText}
        </div>
      </div>
      <EChart className="metric-echart" option={option} onVisibleRangeChange={onVisibleRangeChange} minVisibleSec={1} />
    </div>
  );
}
