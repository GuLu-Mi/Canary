export function formatSummary(value: unknown, unit?: string | null): string {
  const numberValue = Number(value);
  if (value === undefined || value === null || Number.isNaN(numberValue)) return "-";
  return `${numberValue.toFixed(2)}${unit || ""}`;
}

export function parseTimestamp(value: unknown): number | null {
  if (!value) return null;
  const text = String(value).trim();
  if (!text) return null;

  let normalized = text.replace(/Z$/, "+00:00");
  const hasTimezone = /(?:Z|[+-]\d{2}:\d{2})$/.test(text);
  if (!hasTimezone) {
    if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$/.test(normalized)) {
      normalized = `${normalized.replace(" ", "T")}:00+08:00`;
    } else if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(normalized)) {
      normalized = `${normalized.replace(" ", "T")}+08:00`;
    } else if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(normalized)) {
      normalized = `${normalized}+08:00`;
    }
  }

  const timestamp = Date.parse(normalized);
  return Number.isFinite(timestamp) ? timestamp : null;
}

export function decimalPlacesForStep(step: number): number {
  if (!Number.isFinite(step) || step <= 0) return 2;
  if (step >= 100) return 0;
  if (step >= 10) return 0;
  if (step >= 1) return 1;
  if (step >= 0.1) return 2;
  return Math.min(4, Math.ceil(-Math.log10(step)));
}

export function formatAxisNumber(value: number, step = 1): string {
  if (!Number.isFinite(value)) return "-";
  const digits = decimalPlacesForStep(step);
  const normalized = Math.abs(value) < 10 ** -(digits + 1) ? 0 : Number(value);
  return normalized.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatMetricValue(value: number, unit?: string | null, step = 1): string {
  if (!Number.isFinite(value)) return "-";
  return `${formatAxisNumber(value, step)}${unit || ""}`;
}

export function formatDuration(seconds: number, step = 1): string {
  if (!Number.isFinite(seconds)) return "-";
  const safeSeconds = Math.max(0, Number(seconds));
  if (safeSeconds >= 3600) {
    const totalMinutes = Math.round(safeSeconds / 60);
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    return `${hours}小时${minutes}分`;
  }
  if (safeSeconds >= 60) {
    const totalSeconds = Math.round(safeSeconds);
    const minutes = Math.floor(totalSeconds / 60);
    const remainSeconds = totalSeconds % 60;
    return `${minutes}分${remainSeconds}秒`;
  }
  return `${safeSeconds.toFixed(step >= 10 ? 0 : step >= 1 ? 1 : 2)}秒`;
}

export function niceStep(range: number, targetTickCount = 5): number {
  if (!Number.isFinite(range) || range <= 0) return 1;
  const roughStep = range / Math.max(targetTickCount - 1, 1);
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const residual = roughStep / magnitude;
  if (residual <= 1) return magnitude;
  if (residual <= 2) return 2 * magnitude;
  if (residual <= 5) return 5 * magnitude;
  return 10 * magnitude;
}

/** Human-readable browser-local time; never changes the timestamp used by charts. */
export function formatTimestamp(value: unknown, mode: 'datetime' | 'date' | 'time' = 'datetime'): string {
  const timestamp = parseTimestamp(value);
  if (timestamp === null) return '—';
  const options: Intl.DateTimeFormatOptions = {};
  if (mode !== 'time') Object.assign(options, {year:'numeric',month:'2-digit',day:'2-digit'});
  if (mode !== 'date') Object.assign(options, {hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false});
  return new Intl.DateTimeFormat('zh-CN', options).format(timestamp);
}
