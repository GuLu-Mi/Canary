import {
  useCallback,
  useId,
  useMemo,
  useState,
  type KeyboardEvent,
} from "react";
import type { SessionDetail } from "../api/types";
import {
  buildMetricChartOption,
  pickLabelStep,
  readMetricAt,
  type ChartSpec,
} from "../lib/chart";
import {
  formatDuration,
  formatMetricValue,
  formatSummary,
} from "../lib/format";
import { metricStatusText } from "../lib/status";
import { useTheme } from "../theme";
import { EChart } from "./EChart";

export function MetricChart({
  detail,
  spec,
  emptyText,
  duration,
  focused,
  onFocus,
  viewRange,
  onViewRangeChange,
}: {
  detail: SessionDetail;
  spec: ChartSpec;
  emptyText: string;
  duration: number;
  viewRange: { start: number; end: number };
  onViewRangeChange: (range: { start: number; end: number }) => void;
  focused: boolean;
  onFocus: () => void;
}) {
  const readoutId = useId();
  const [cursor, setCursor] = useState<number | null>(null);
  const position = Math.min(cursor ?? duration, duration);
  const onCursorChange = (time: number) =>
    setCursor(Math.max(0, Math.min(time, duration)));
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const bounds = {
      start: (duration * viewRange.start) / 100,
      end: (duration * viewRange.end) / 100,
    };
    const current = Math.max(bounds.start, Math.min(position, bounds.end));
    if (event.key === "Home") onCursorChange(bounds.start);
    else if (event.key === "End") onCursorChange(bounds.end);
    else if (event.key === "ArrowLeft")
      onCursorChange(Math.max(bounds.start, current - 1));
    else if (event.key === "ArrowRight")
      onCursorChange(Math.min(bounds.end, current + 1));
    else if (event.key === "Escape") setCursor(null);
    else return;
    event.preventDefault();
  };
  const { palette } = useTheme();
  const definition = detail.definitions?.find(def => def.metric_id === spec.metricName);
  const group = definition?.group ?? (
    /memory|footprint|resident|_pss_|_rss_/.test(spec.metricName) ? "memory"
      : /fps|energy/.test(spec.metricName) ? "fps"
        : /network|_uid_/.test(spec.metricName) ? "network" : "cpu"
  );
  const color = group === "memory" ? palette.memory
    : group === "fps" || group === "energy" ? palette.fps
      : group === "network" ? palette.network : palette.cpu;
  const option = useMemo(
    () =>
      buildMetricChartOption(detail, spec, {
        duration,
        compact: true,
        colors: palette,
        color,
      }),
    [detail, spec, duration, palette, color],
  );
  const reading = readMetricAt(detail, spec.metricName, position);
  const hasData = spec.points.some(
    (point) => point.value !== null && Number.isFinite(point.value),
  );
  const interrupted =
    ["interrupted","gap"].includes(detail.metric_states?.[spec.metricName]?.state ?? "");
  const statusText = metricStatusText(detail.metric_states?.[spec.metricName], spec.metricName);
  const summary = detail.summary[spec.metricName] as
    { avg?: number; max?: number } | undefined;
  const onVisibleRangeChange = useCallback(
    (seconds: number, width: number) => ({
      xAxis: {
        interval: pickLabelStep(
          seconds,
          Math.min(8, Math.max(1, Math.floor((width - 80) / 70))),
        ),
      },
    }),
    [],
  );
  return (
    <div
      className={`metric-track${focused ? " focused-track" : ""}`}
      data-metric={spec.metricName}
    >
      <div className="track-readout">
        <button
          className="track-focus"
          type="button"
          onClick={onFocus}
          aria-describedby={readoutId}
          aria-pressed={focused}
          aria-label={`${focused ? "退出聚焦" : "聚焦"}${spec.selectionTitle ?? spec.title}`}
        >
          <span className="track-label">
            <i style={{ background: color }} />
            {spec.title}
          </span>
          <span id={readoutId} className="track-reading">
            <strong className="track-value">
              {reading ? formatMetricValue(reading.value) : "—"}
              <small>{spec.unit}</small>
            </strong>
            {spec.context ? <span className="track-sample">{spec.context}</span> : null}
            {statusText ? <span role="status" className="track-sample">{statusText}</span> : null}
            {spec.metricName === "android_uid_total_kibps" ? <span className="track-sample">{[["android_uid_rx_kibps","下载"],["android_uid_tx_kibps","上传"]].map(([id,label])=>{const item=readMetricAt(detail,id,position);return `${label} ${item ? formatMetricValue(item.value) : "—"} ${spec.unit}`;}).join(" · ")}</span> : null}
            <span className="track-summary">
              {definition?.aggregation === "cumulative" ? <>当前累计 {formatSummary(spec.points.filter(point=>point.value!==null).at(-1)?.value)}</> : <>平均 {formatSummary(summary?.avg)} · 峰值 {formatSummary(summary?.max)}</>}
            </span>
            <span className="track-sample">
              {reading
                ? `采样于 ${formatDuration(reading.timeSec)}`
                : interrupted
                  ? "采样中断"
                  : "当前无样本"}
            </span>
          </span>
        </button>
        <button
          type="button"
          className="quiet-btn track-reset"
          disabled={viewRange.start === 0 && viewRange.end === 100}
          aria-label={`还原${spec.title}缩放`}
          onClick={() => {
            onViewRangeChange({ start: 0, end: 100 });
            setCursor(null);
          }}
        >
          还原缩放
        </button>
      </div>
      {hasData ? (
        <EChart
          className="metric-echart"
          option={option}
          minVisibleSec={1}
          viewRange={viewRange}
          onViewRangeChange={onViewRangeChange}
          cursor={cursor ?? undefined}
          cursorColor={palette.muted}
          onCursorChange={onCursorChange}
          onCursorLeave={() => setCursor(null)}
          onKeyDown={onKeyDown}
          ariaLabel={`${spec.selectionTitle ?? spec.title}图表，左右方向键查看样本，Home 和 End 跳到两端，Esc 返回最新`}
          describedBy={readoutId}
          onVisibleRangeChange={onVisibleRangeChange}
        />
      ) : (
        <div className="track-empty">{emptyText}</div>
      )}
    </div>
  );
}
