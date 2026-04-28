import { state, STATUS_LABELS } from "./state.js";

export function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

export function statusLabel(status) {
  return STATUS_LABELS[status] || status || "-";
}

export function normalizeSearchTerm(value) {
  return String(value || "")
    .trim()
    .toLowerCase();
}

export function setEmpty(el, text) {
  el.innerHTML = `<div class="empty">${text}</div>`;
}

export function setActiveListOption(nodes, index, stateKey, { scroll = true } = {}) {
  if (!nodes.length) {
    state[stateKey] = -1;
    return;
  }
  const nextIndex = Math.max(0, Math.min(index, nodes.length - 1));
  state[stateKey] = nextIndex;
  nodes.forEach((node, nodeIndex) => {
    node.classList.toggle("active", nodeIndex === nextIndex);
  });
  if (scroll) {
    nodes[nextIndex].scrollIntoView({ block: "nearest" });
  }
}

export function resetListViewport(container) {
  container.scrollTop = 0;
  container.scrollLeft = 0;
}

export function formatSummary(value, unit) {
  if (value === undefined || value === null || Number.isNaN(value)) return "-";
  return `${Number(value).toFixed(2)}${unit || ""}`;
}

export function parseTimestamp(value) {
  if (!value) return null;
  const text = String(value).trim();
  if (!text) return null;

  // 后端会把 session.started_at / ended_at 格式化成北京时间字符串，
  // 这里显式补上 +08:00，避免浏览器按 UTC 或本地规则歧义解析。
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

export function decimalPlacesForStep(step) {
  if (!Number.isFinite(step) || step <= 0) return 2;
  if (step >= 100) return 0;
  if (step >= 10) return 0;
  if (step >= 1) return 1;
  if (step >= 0.1) return 2;
  return Math.min(4, Math.ceil(-Math.log10(step)));
}

export function formatAxisNumber(value, step = 1) {
  if (!Number.isFinite(value)) return "-";
  const digits = decimalPlacesForStep(step);
  const normalized = Math.abs(value) < 10 ** -(digits + 1) ? 0 : Number(value);
  return normalized.toLocaleString("zh-CN", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function formatMetricValue(value, unit, step = 1) {
  if (!Number.isFinite(value)) return "-";
  return `${formatAxisNumber(value, step)}${unit || ""}`;
}

export function formatDuration(seconds, step = 1) {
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

export function niceStep(range, targetTickCount = 5) {
  if (!Number.isFinite(range) || range <= 0) return 1;
  const roughStep = range / Math.max(targetTickCount - 1, 1);
  const magnitude = 10 ** Math.floor(Math.log10(roughStep));
  const residual = roughStep / magnitude;
  if (residual <= 1) return magnitude;
  if (residual <= 2) return 2 * magnitude;
  if (residual <= 5) return 5 * magnitude;
  return 10 * magnitude;
}

export function readNonNegativeThreshold(input, label) {
  const rawValue = input.value.trim();
  if (!rawValue) return null;
  const value = Number(rawValue);
  if (Number.isNaN(value)) {
    throw new Error(`${label}必须是数字`);
  }
  if (value < 0) {
    throw new Error(`${label}不能小于 0`);
  }
  const max = input.max ? Number(input.max) : null;
  if (max !== null && !Number.isNaN(max) && value > max) {
    throw new Error(`${label}不能大于 ${max}`);
  }
  return value;
}

export function bindNonNegativeNumberInput(input) {
  input.addEventListener("keydown", (event) => {
    if (["-", "+", "e", "E"].includes(event.key)) {
      event.preventDefault();
    }
  });

  input.addEventListener("input", () => {
    const rawValue = input.value.trim();
    if (!rawValue) return;
    if (rawValue === "-") {
      input.value = "";
      return;
    }
    if (rawValue.startsWith("-")) {
      input.value = rawValue.replace(/^-+/, "");
      return;
    }
    const value = Number(rawValue);
    if (!Number.isNaN(value) && value < 0) {
      input.value = "0";
      return;
    }
    const max = input.max ? Number(input.max) : null;
    if (max !== null && !Number.isNaN(max) && !Number.isNaN(value) && value > max) {
      input.value = String(max);
    }
  });
}
