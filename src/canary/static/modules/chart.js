import { MAX_RENDER_POINTS_PER_METRIC } from "./state.js";
import { els } from "./dom.js";
import { escapeHtml, parseTimestamp, formatAxisNumber, formatMetricValue, formatDuration, niceStep } from "./utils.js";

export const CHART_DEFINITIONS = {
  cpu_usage: { title: "CPU 使用率", unit: "%" },
  phys_footprint_mb: { title: "物理内存", unit: "MB" },
  resident_size_mb: { title: "常驻内存", unit: "MB" },
  app_network_kbps: { title: "网络", unit: "KB/s", padTrailingZeroGap: true },
  app_fps: { title: "屏幕帧率", unit: "FPS" },
  app_energy_impact: { title: "应用累计耗电", unit: "分", hideExtrema: true, latestValueLabel: "当前累计" },
  battery_temp_c: { title: "电池温度", unit: "℃" },
};

export function isHiddenMetric(metricName) {
  return (
    metricName === "battery_current_ma" ||
    metricName === "battery_level" ||
    metricName === "battery_voltage_mv" ||
    metricName === "virtual_size_mb" ||
    metricName.startsWith("energy")
  );
}

export function prettyMetricName(metricName) {
  if (CHART_DEFINITIONS[metricName]) return CHART_DEFINITIONS[metricName].title;
  return metricName
    .replaceAll("_", " ")
    .replaceAll(".", " / ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function buildYAxis(values, targetTickCount = 5) {
  const minValue = Math.min(...values);
  const maxValue = Math.max(...values);
  if (minValue === maxValue) {
    const padding = Math.max(Math.abs(maxValue) * 0.12, 1);
    const nextMin = minValue >= 0 ? Math.max(0, minValue - padding) : minValue - padding;
    const nextMax = maxValue + padding;
    const step = niceStep(nextMax - nextMin, targetTickCount);
    const axisMin = Math.floor(nextMin / step) * step;
    const axisMax = Math.ceil(nextMax / step) * step;
    const ticks = [];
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
  const ticks = [];
  for (let value = axisMin; value <= axisMax + step * 0.5; value += step) {
    ticks.push(Number(value.toFixed(6)));
  }
  return { min: axisMin, max: axisMax, ticks, step };
}

function buildTimeAxis(totalDurationSec, targetTickCount = 5) {
  const safeDuration = Math.max(Number(totalDurationSec) || 0, 1);
  const step = safeDuration / Math.max(targetTickCount - 1, 1);
  const ticks = [];
  for (let index = 0; index < targetTickCount; index += 1) {
    ticks.push((safeDuration * index) / Math.max(targetTickCount - 1, 1));
  }
  return { min: 0, max: safeDuration, ticks, step };
}

function normalizeChartPoints(points, detail) {
  const session = detail.session || {};
  const startedAt = parseTimestamp(session.started_at);
  const endedAt = parseTimestamp(session.ended_at);
  const normalized = points.reduce((accumulator, point, index) => {
    const value = Number(point.value);
    if (!Number.isFinite(value)) return accumulator;

    const pointTs = parseTimestamp(point.ts);
    const elapsedSec =
      startedAt !== null && pointTs !== null ? Math.max(0, (pointTs - startedAt) / 1000) : null;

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
      timeSec:
        point.elapsedSec !== null ? point.elapsedSec : (index / fallbackDenominator) * totalDurationSec,
    })),
  };
}

function padLeadingZeroGap(points) {
  if (!points.length) return points;
  const firstPoint = points[0];
  if (!Number.isFinite(firstPoint.timeSec) || firstPoint.timeSec <= 0) return points;
  const padded = [{ timeSec: 0, value: 0 }];
  if (firstPoint.value !== 0) {
    padded.push({ timeSec: firstPoint.timeSec, value: 0 });
  }
  return [...padded, ...points];
}

function padTrailingValueGap(points, totalDurationSec, fillValue = 0) {
  if (!points.length) return points;
  const lastPoint = points[points.length - 1];
  if (!Number.isFinite(lastPoint.timeSec) || lastPoint.timeSec >= totalDurationSec) return points;
  if (lastPoint.value !== fillValue) {
    return [...points, { timeSec: lastPoint.timeSec, value: fillValue }, { timeSec: totalDurationSec, value: fillValue }];
  }
  return [...points, { timeSec: totalDurationSec, value: fillValue }];
}

function compressChartPoints(points, maxPoints = MAX_RENDER_POINTS_PER_METRIC) {
  if (points.length <= maxPoints) return points;
  const bucketSize = Math.ceil(points.length / maxPoints);
  const compressed = [];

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

function buildChartSpecs(detail) {
  const selected = new Set((detail.session && detail.session.metrics) || []);
  const metrics = detail.metrics || {};
  const specs = [];
  const seen = new Set();

  const addSpec = (metricName, fallbackTitle, fallbackUnit = "") => {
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

function renderChart(detail, title, points, unit, emptyText = "等待数据", options = {}) {
  const series = normalizeChartPoints(points, detail);
  const actualValues = series.points.map((item) => item.value);
  let plottedPoints = padLeadingZeroGap(series.points);
  if (options.padTrailingZeroGap) {
    plottedPoints = padTrailingValueGap(plottedPoints, series.totalDurationSec, 0);
  }
  const renderPoints = compressChartPoints(plottedPoints);
  const axisValues = plottedPoints.map((item) => item.value);
  if (!actualValues.length) {
    return `
      <div class="chart-card">
        <div class="title">${escapeHtml(title)}</div>
        <div class="empty">${escapeHtml(emptyText)}</div>
      </div>
    `;
  }
  const width = 860;
  const height = 260;
  const padding = { top: 24, right: 24, bottom: 44, left: 72 };
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const yAxis = buildYAxis(axisValues);
  const xAxis = buildTimeAxis(series.totalDurationSec);
  const latest = actualValues[actualValues.length - 1];
  const min = Math.min(...actualValues);
  const max = Math.max(...actualValues);
  const coords = renderPoints.map((point) => {
    const x = padding.left + (point.timeSec / Math.max(xAxis.max, 1)) * plotWidth;
    const y =
      padding.top +
      (1 - (point.value - yAxis.min) / Math.max(yAxis.max - yAxis.min, 1)) * plotHeight;
    return { x, y, value: point.value };
  });
  const polyline = coords.map(({ x, y }) => `${x},${y}`).join(" ");
  const lastPoint = coords[coords.length - 1];
  const summaryText = `Min ${formatMetricValue(min, unit, yAxis.step)} · Max ${formatMetricValue(max, unit, yAxis.step)}`;
  const horizontalGrid = yAxis.ticks
    .map((tick) => {
      const y =
        padding.top + (1 - (tick - yAxis.min) / Math.max(yAxis.max - yAxis.min, 1)) * plotHeight;
      return `
        <line x1="${padding.left}" y1="${y}" x2="${width - padding.right}" y2="${y}" stroke="#dbe7f2" stroke-dasharray="4 4"></line>
        <text x="${padding.left - 10}" y="${y + 4}" text-anchor="end" font-size="12" fill="#60758b">${escapeHtml(
          formatAxisNumber(tick, yAxis.step)
        )}</text>
      `;
    })
    .join("");
  const verticalGrid = xAxis.ticks
    .map((tick) => {
      const x = padding.left + (tick / Math.max(xAxis.max, 1)) * plotWidth;
      return `
        <line x1="${x}" y1="${padding.top}" x2="${x}" y2="${height - padding.bottom}" stroke="#eef4f9"></line>
        <text x="${x}" y="${height - 16}" text-anchor="middle" font-size="12" fill="#60758b">${escapeHtml(
          formatDuration(tick, xAxis.step)
        )}</text>
      `;
    })
    .join("");
  return `
    <div class="chart-card">
      <div class="chart-card-head">
        <div class="title">${escapeHtml(title)}</div>
        <div class="chart-meta">${escapeHtml(summaryText)}</div>
      </div>
      <svg viewBox="0 0 ${width} ${height}" preserveAspectRatio="none">
        <rect x="0" y="0" width="${width}" height="${height}" rx="18" fill="#f7fbff"></rect>
        ${horizontalGrid}
        ${verticalGrid}
        <line
          x1="${padding.left}"
          y1="${height - padding.bottom}"
          x2="${width - padding.right}"
          y2="${height - padding.bottom}"
          stroke="#a8bfd6"
        ></line>
        <line
          x1="${padding.left}"
          y1="${padding.top}"
          x2="${padding.left}"
          y2="${height - padding.bottom}"
          stroke="#a8bfd6"
        ></line>
        ${coords.length > 1 ? `<polyline fill="none" stroke="#0b6fbf" stroke-width="3" points="${polyline}"></polyline>` : ""}
        <circle cx="${lastPoint.x}" cy="${lastPoint.y}" r="4" fill="#0b6fbf"></circle>
        <text
          x="${padding.left + plotWidth / 2}"
          y="${height - 2}"
          text-anchor="middle"
          font-size="12"
          fill="#60758b"
        >运行时间</text>
        <text
          x="20"
          y="${padding.top + plotHeight / 2}"
          text-anchor="middle"
          font-size="12"
          fill="#60758b"
          transform="rotate(-90 20 ${padding.top + plotHeight / 2})"
        >${escapeHtml(unit ? `数值 (${unit})` : "数值")}</text>
      </svg>
    </div>
  `;
}

function waitingReason(detail, metricName) {
  const logs = (detail.logs || []).slice(-40);
  const platformMessages = logs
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

export function renderCharts(detail) {
  const specs = buildChartSpecs(detail);
  const cards = specs.map((spec) =>
    renderChart(
      detail,
      spec.title,
      spec.points,
      spec.unit,
      waitingReason(detail, spec.metricName),
      CHART_DEFINITIONS[spec.metricName] || {}
    )
  );
  els.chartGrid.innerHTML = cards.length ? cards.join("") : `<div class="empty">会话启动后，这里会显示实时曲线</div>`;
}
