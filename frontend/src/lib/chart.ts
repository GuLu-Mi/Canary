import type { EChartsOption } from "echarts";
import type { MetricGap, MetricPoint, SessionDetail } from "../api/types";
import { formatAxisNumber, formatDuration, formatMetricValue, niceStep, parseTimestamp } from "./format";
import { CHART_DEFINITIONS, isHiddenMetric, prettyMetricName } from "./metrics";

const MAX_RENDER_POINTS_PER_METRIC = 800;

export interface ChartSpec {
  metricName: string;
  title: string;
  unit: string;
  points: MetricPoint[];
}

export interface RenderChartData {
  title: string;
  unit: string;
  emptyText: string;
  width: number;
  height: number;
  padding: { top: number; right: number; bottom: number; left: number };
  horizontalGrid: Array<{ y: number; label: string }>;
  verticalGrid: Array<{ x: number; label: string }>;
  polyline: string;
  lastPoint: { x: number; y: number } | null;
  summaryText: string;
  hasData: boolean;
}

interface TimedPoint {
  timeSec: number;
  value: number;
}

function metricMap(detail: SessionDetail): Record<string, MetricPoint[]> {
  return detail.metrics ?? {};
}

function buildYAxis(values: number[], targetTickCount = 5) {
  const minValue = Math.min(...values);
  const maxValue = Math.max(...values);
  if (minValue === maxValue) {
    const padding = Math.max(Math.abs(maxValue) * 0.12, 1);
    const nextMin = minValue >= 0 ? Math.max(0, minValue - padding) : minValue - padding;
    const nextMax = maxValue + padding;
    const step = niceStep(nextMax - nextMin, targetTickCount);
    const axisMin = Math.floor(nextMin / step) * step;
    const axisMax = Math.ceil(nextMax / step) * step;
    const ticks: number[] = [];
    for (let value = axisMin; value <= axisMax + step * 0.5; value += step) {
      ticks.push(Number(value.toFixed(6)));
    }
    return { min: axisMin, max: axisMax, ticks, step };
  }

  const padding = (maxValue - minValue) * 0.08;
  const paddedMin = minValue >= 0 ? Math.max(0, minValue - padding) : minValue - padding;
  const paddedMax = maxValue + padding;
  const step = niceStep(paddedMax - paddedMin, targetTickCount);
  const axisMin = Math.floor(paddedMin / step) * step;
  const axisMax = Math.ceil(paddedMax / step) * step;
  const ticks: number[] = [];
  for (let value = axisMin; value <= axisMax + step * 0.5; value += step) {
    ticks.push(Number(value.toFixed(6)));
  }
  return { min: axisMin, max: axisMax, ticks, step };
}

function buildTimeAxis(totalDurationSec: number, targetTickCount = 5) {
  const safeDuration = Math.max(Number(totalDurationSec) || 0, 1);
  const step = safeDuration / Math.max(targetTickCount - 1, 1);
  const ticks: number[] = [];
  for (let index = 0; index < targetTickCount; index += 1) {
    ticks.push((safeDuration * index) / Math.max(targetTickCount - 1, 1));
  }
  return { min: 0, max: safeDuration, ticks, step };
}

function normalizeChartPoints(points: MetricPoint[], detail: SessionDetail): { points: TimedPoint[]; totalDurationSec: number } {
  const startedAt = parseTimestamp(detail.session?.started_at);
  const endedAt = parseTimestamp(detail.session?.ended_at);
  const normalized = points.reduce<Array<{ index: number; value: number; elapsedSec: number | null }>>((accumulator, point, index) => {
    const value = Number(point.value);
    if (!Number.isFinite(value)) return accumulator;

    const pointTs = parseTimestamp(point.ts);
    const elapsedSec = startedAt !== null && pointTs !== null ? Math.max(0, (pointTs - startedAt) / 1000) : null;

    accumulator.push({
      index,
      value,
      elapsedSec,
    });
    return accumulator;
  }, []);

  if (!normalized.length) {
    return { points: [], totalDurationSec: 0 };
  }

  const maxElapsed = normalized.reduce((maxValue, point) => {
    if (point.elapsedSec === null) return maxValue;
    return Math.max(maxValue, point.elapsedSec);
  }, 0);

  let totalDurationSec = 0;
  if (startedAt !== null) {
    if (endedAt !== null) {
      totalDurationSec = Math.max(0, (endedAt - startedAt) / 1000);
    } else if (detail.live) {
      totalDurationSec = Math.max(0, (Date.now() - startedAt) / 1000);
    }
  }
  totalDurationSec = Math.max(totalDurationSec, maxElapsed);
  if (totalDurationSec <= 0) {
    totalDurationSec = Math.max(normalized.length - 1, 1);
  }

  const fallbackDenominator = Math.max(normalized.length - 1, 1);
  return {
    totalDurationSec,
    points: normalized.map((point, index) => ({
      value: point.value,
      timeSec: point.elapsedSec !== null ? point.elapsedSec : (index / fallbackDenominator) * totalDurationSec,
    })),
  };
}

function elapsedSessionSeconds(timestamp: string | null | undefined, detail: SessionDetail): number | null {
  const startedAt = parseTimestamp(detail.session?.started_at);
  const pointTs = parseTimestamp(timestamp);
  if (startedAt === null || pointTs === null) return null;
  return Math.max(0, (pointTs - startedAt) / 1000);
}

export function buildGapAwareLineData(points: MetricPoint[], gaps: MetricGap[], detail: SessionDetail): Array<[number, number | null]> {
  const series = normalizeChartPoints(points, detail);
  const values = series.points.map((point) => ({ timeSec: point.timeSec, value: point.value as number | null, order: 1 }));

  gaps.forEach((gap) => {
    const startSec = elapsedSessionSeconds(gap.start_ts, detail);
    if (startSec === null) return;
    values.push({ timeSec: startSec, value: null, order: 0 });
    const endSec = elapsedSessionSeconds(gap.end_ts, detail);
    if (endSec !== null) {
      values.push({ timeSec: endSec, value: null, order: 0 });
    }
  });

  return values
    .sort((left, right) => (left.timeSec === right.timeSec ? left.order - right.order : left.timeSec - right.timeSec))
    .map((point) => [point.timeSec, point.value]);
}

function buildGapMarkAreas(gaps: MetricGap[], detail: SessionDetail): Array<[{ xAxis: number }, { xAxis: number }]> {
  return gaps.flatMap((gap) => {
    const startSec = elapsedSessionSeconds(gap.start_ts, detail);
    const endSec = elapsedSessionSeconds(gap.end_ts, detail);
    if (startSec === null || endSec === null) return [];
    return [[{ xAxis: startSec }, { xAxis: endSec }]];
  });
}

export function buildMetricChartOption(detail: SessionDetail, spec: ChartSpec): EChartsOption {
  const gaps = detail.metric_gaps?.[spec.metricName] ?? [];
  const markAreas = buildGapMarkAreas(gaps, detail);
  const yAxisName = spec.unit ? `数值 (${spec.unit})` : "数值";

  // 根据会话已运行时长，选择 X 轴初始标签步长；dataZoom 缩放后由 EChart 组件动态重算 interval
  const { totalDurationSec } = normalizeChartPoints(spec.points, detail);
  const labelStep = pickLabelStep(totalDurationSec);
  // X 轴右端向上对齐到 60 的整数倍，避免出现大段右侧空白
  const xAxisMax = computeXAxisMax(totalDurationSec);

  return {
    animation: false,
    grid: {
      top: 26,
      right: 26,
      bottom: 64,
      left: 64,
      containLabel: false,
    },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross" },
      valueFormatter: (value) => (value === null || value === undefined ? "-" : formatMetricValue(Number(value), spec.unit)),
    },
    xAxis: {
      type: "value",
      min: 0,
      max: xAxisMax,
      interval: labelStep,
      axisLabel: {
        color: "#60758b",
        formatter: (value: number) => formatDuration(Number(value), 1),
      },
      splitLine: { lineStyle: { color: "#eef4f9" } },
    },
    yAxis: {
      type: "value",
      name: yAxisName,
      nameLocation: "middle",
      nameGap: 46,
      axisLabel: {
        color: "#60758b",
        formatter: (value: number) => formatAxisNumber(Number(value), niceStep(Math.abs(Number(value)) || 1)),
      },
      splitLine: { lineStyle: { color: "#dbe7f2", type: "dashed" } },
    },
    dataZoom: [
      // minValueSpan: 1 → 缩放/拖动时窗口下限 1 秒，禁止放大到亚秒级
      { type: "inside", xAxisIndex: 0, filterMode: "none", minValueSpan: 1 },
      { type: "slider", xAxisIndex: 0, filterMode: "none", height: 28, bottom: 8, minValueSpan: 1 },
    ],
    series: [
      {
        name: spec.title,
        type: "line",
        data: buildGapAwareLineData(spec.points, gaps, detail),
        sampling: "lttb",
        connectNulls: false,
        showSymbol: false,
        smooth: false,
        lineStyle: { color: "#0b6fbf", width: 2.4 },
        itemStyle: { color: "#0b6fbf" },
        emphasis: { focus: "series" },
        markArea: {
          silent: true,
          itemStyle: { color: "rgba(96, 117, 139, 0.14)" },
          data: markAreas,
        },
      },
    ],
  };
}

/**
 * 根据可见时长选择 X 轴标签步长（单位：秒）。
 * 同一份档位表必须与 src/canary/templates/report.html 中的 pickLabelStep 保持一致。
 *
 * 设计：密度感知。可见区间 / TARGET_LABEL_COUNT 得到原始步长，再向上对齐到
 * NICE_STEPS 中第一个不小于该值的"友好刻度"。这样不论 dataZoom 把窗口缩到多窄，
 * 可视区里的标签数量始终接近 TARGET_LABEL_COUNT，不会出现挤成一堆的情况。
 *
 * 旧版"按全宽 visible 秒数分档"的策略在 dataZoom 缩小可视区后会失效——
 * 因为 ECharts 数值轴 ticks 按 [min, max] 全段以 interval 切分，可视区像素被
 * dataZoom 压窄后单位秒数对应的像素也变小，固定 interval 导致标签密度爆炸。
 */
const NICE_STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1200, 1800, 3600, 7200];
const TARGET_LABEL_COUNT = 8;

export function pickLabelStep(visibleDurationSec: number): number {
  if (!Number.isFinite(visibleDurationSec) || visibleDurationSec <= 0) return NICE_STEPS[0];
  const rawStep = visibleDurationSec / TARGET_LABEL_COUNT;
  for (const step of NICE_STEPS) {
    if (step >= rawStep) return step;
  }
  return NICE_STEPS[NICE_STEPS.length - 1];
}

/**
 * X 轴右端向上对齐到 60 的整数倍，保证右端空白 ≤ 60 秒；至少 60 秒以兜底极短会话。
 */
export function computeXAxisMax(totalDurationSec: number): number {
  return Math.max(60, Math.ceil(totalDurationSec / 60) * 60);
}

function padTrailingValueGap(points: TimedPoint[], totalDurationSec: number, fillValue = 0): TimedPoint[] {
  if (!points.length) return points;
  const lastPoint = points[points.length - 1];
  if (!Number.isFinite(lastPoint.timeSec) || lastPoint.timeSec >= totalDurationSec) return points;
  if (lastPoint.value !== fillValue) {
    return [...points, { timeSec: lastPoint.timeSec, value: fillValue }, { timeSec: totalDurationSec, value: fillValue }];
  }
  return [...points, { timeSec: totalDurationSec, value: fillValue }];
}

function compressChartPoints(points: TimedPoint[], maxPoints = MAX_RENDER_POINTS_PER_METRIC): TimedPoint[] {
  if (points.length <= maxPoints) return points;
  const bucketSize = Math.ceil(points.length / maxPoints);
  const compressed: TimedPoint[] = [];

  for (let start = 0; start < points.length; start += bucketSize) {
    const bucket = points.slice(start, start + bucketSize);
    if (!bucket.length) continue;
    if (bucket.length <= 2) {
      compressed.push(...bucket);
      continue;
    }

    const first = bucket[0];
    const last = bucket[bucket.length - 1];
    let minPoint = first;
    let maxPoint = first;
    for (const point of bucket) {
      if (point.value < minPoint.value) minPoint = point;
      if (point.value > maxPoint.value) maxPoint = point;
    }

    const bucketPoints = [first, minPoint, maxPoint, last]
      .filter((point, index, all) => all.indexOf(point) === index)
      .sort((left, right) => left.timeSec - right.timeSec);
    compressed.push(...bucketPoints);
  }

  return compressed;
}

export function buildChartSpecs(detail: SessionDetail): ChartSpec[] {
  const selected = new Set(detail.session?.metrics ?? []);
  const metrics = metricMap(detail);
  const specs: ChartSpec[] = [];
  const seen = new Set<string>();

  const addSpec = (metricName: string, fallbackTitle?: string, fallbackUnit = "") => {
    if (seen.has(metricName)) return;
    seen.add(metricName);
    const definition = CHART_DEFINITIONS[metricName] || {};
    specs.push({
      metricName,
      title: definition.title || fallbackTitle || prettyMetricName(metricName),
      unit: definition.unit || fallbackUnit || "",
      points: metrics[metricName] || [],
    });
  };

  if (selected.has("cpu")) {
    addSpec("cpu_usage");
  }
  if (selected.has("memory")) {
    addSpec("phys_footprint_mb");
    addSpec("resident_size_mb");
  }
  if (selected.has("network")) {
    addSpec("app_network_kbps");
  }
  if (selected.has("fps")) {
    addSpec("app_fps");
  }
  if (selected.has("battery")) {
    addSpec("app_energy_impact");
    addSpec("battery_temp_c");
  }

  Object.keys(metrics).forEach((metricName) => {
    if (isHiddenMetric(metricName)) return;
    addSpec(metricName);
  });

  return specs;
}

export function buildRenderChartData(detail: SessionDetail, spec: ChartSpec, emptyText = "等待数据"): RenderChartData {
  const definition = CHART_DEFINITIONS[spec.metricName] || {};
  const series = normalizeChartPoints(spec.points, detail);
  const actualValues = series.points.map((item) => item.value);
  let plottedPoints = series.points;
  if (definition.padTrailingZeroGap) {
    plottedPoints = padTrailingValueGap(plottedPoints, series.totalDurationSec, 0);
  }
  const renderPoints = compressChartPoints(plottedPoints);
  const axisValues = plottedPoints.map((item) => item.value);
  const width = 860;
  const height = 260;
  const padding = { top: 24, right: 24, bottom: 44, left: 72 };

  if (!actualValues.length) {
    return {
      title: spec.title,
      unit: spec.unit,
      emptyText,
      width,
      height,
      padding,
      horizontalGrid: [],
      verticalGrid: [],
      polyline: "",
      lastPoint: null,
      summaryText: "",
      hasData: false,
    };
  }

  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const yAxis = buildYAxis(axisValues);
  const xAxis = buildTimeAxis(series.totalDurationSec);
  const min = Math.min(...actualValues);
  const max = Math.max(...actualValues);
  const coords = renderPoints.map((point) => {
    const x = padding.left + (point.timeSec / Math.max(xAxis.max, 1)) * plotWidth;
    const y = padding.top + (1 - (point.value - yAxis.min) / Math.max(yAxis.max - yAxis.min, 1)) * plotHeight;
    return { x, y, value: point.value };
  });
  const polyline = coords.map(({ x, y }) => `${x},${y}`).join(" ");
  const lastPoint = coords.length ? { x: coords[coords.length - 1].x, y: coords[coords.length - 1].y } : null;
  const summaryText = `Min ${formatMetricValue(min, spec.unit, yAxis.step)} · Max ${formatMetricValue(max, spec.unit, yAxis.step)}`;
  const horizontalGrid = yAxis.ticks.map((tick) => {
    const y = padding.top + (1 - (tick - yAxis.min) / Math.max(yAxis.max - yAxis.min, 1)) * plotHeight;
    return { y, label: formatAxisNumber(tick, yAxis.step) };
  });
  const verticalGrid = xAxis.ticks.map((tick) => {
    const x = padding.left + (tick / Math.max(xAxis.max, 1)) * plotWidth;
    return { x, label: formatDuration(tick, xAxis.step) };
  });

  return {
    title: spec.title,
    unit: spec.unit,
    emptyText,
    width,
    height,
    padding,
    horizontalGrid,
    verticalGrid,
    polyline,
    lastPoint,
    summaryText,
    hasData: true,
  };
}
