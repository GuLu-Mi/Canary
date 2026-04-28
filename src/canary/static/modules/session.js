import { state, MAX_LIVE_POINTS_PER_METRIC, APP_STATE, COLLECTION_ENABLED, SHOW_NODES, SESSION_HEARTBEAT_INTERVAL_MS } from "./state.js";
import { els, metricCheckboxes } from "./dom.js";
import { api, wsUrl } from "./api.js";
import { setEmpty, readNonNegativeThreshold } from "./utils.js";
import { setDeviceValue, loadApps } from "./combobox.js";
import { setCollectionLock } from "./lock.js";
import { renderCharts } from "./chart.js";
import {
  renderDevices, renderNodes, renderSessions,
  renderDetail, renderSummary, renderLogs, renderAlerts,
  renderCompareDetail, setHomeTab, syncSelectedSessionCard,
  syncSessionActionButton, sessionActionState, syncDetailNavigation,
} from "./render.js";

// ---------------------------------------------------------------------------
// Module-private timer state
// ---------------------------------------------------------------------------

let sessionHeartbeatTimer = null;
let sessionHeartbeatSessionId = null;
let pageExitStopSessionId = null;
let detailPollTimer = null;
let detailPollSessionId = null;
let detailPollInFlight = false;

// ---------------------------------------------------------------------------
// Session heartbeat
// ---------------------------------------------------------------------------

export function isLiveCollectingSession(detail = state.detail) {
  const session = detail?.session;
  return (
    state.detailMode === "session" &&
    !!detail?.live &&
    !!session &&
    ["queued", "starting", "running"].includes(session.status) &&
    state.stopping !== session.id
  );
}

async function sendSessionHeartbeat(sessionId) {
  if (!sessionId) return;
  try {
    await fetch(`/api/sessions/${sessionId}/heartbeat`, {
      method: "POST",
      keepalive: true,
    });
  } catch (_error) {
    // 心跳失败交给服务端超时兜底，无需打断当前页面操作
  }
}

export function stopSessionHeartbeat() {
  if (sessionHeartbeatTimer) {
    window.clearInterval(sessionHeartbeatTimer);
    sessionHeartbeatTimer = null;
  }
  sessionHeartbeatSessionId = null;
}

export function syncSessionHeartbeat(detail = state.detail) {
  if (!isLiveCollectingSession(detail)) {
    stopSessionHeartbeat();
    return;
  }
  const sessionId = detail.session.id;
  if (sessionHeartbeatSessionId === sessionId && sessionHeartbeatTimer) {
    return;
  }
  stopSessionHeartbeat();
  sessionHeartbeatSessionId = sessionId;
  void sendSessionHeartbeat(sessionId);
  sessionHeartbeatTimer = window.setInterval(() => {
    if (sessionHeartbeatSessionId !== sessionId) return;
    void sendSessionHeartbeat(sessionId);
  }, SESSION_HEARTBEAT_INTERVAL_MS);
}

// ---------------------------------------------------------------------------
// Detail polling
// ---------------------------------------------------------------------------

export function stopDetailPolling() {
  if (detailPollTimer) {
    window.clearInterval(detailPollTimer);
    detailPollTimer = null;
  }
  detailPollSessionId = null;
  detailPollInFlight = false;
}

async function pollSelectedSessionDetail() {
  if (!detailPollSessionId || detailPollInFlight || state.currentSessionId !== detailPollSessionId) {
    if (state.currentSessionId !== detailPollSessionId) {
      stopDetailPolling();
    }
    return;
  }
  detailPollInFlight = true;
  try {
    const detail = await api(`/api/sessions/${detailPollSessionId}`);
    if (state.currentSessionId === detailPollSessionId) {
      renderDetail(detail);
    }
    if (!detail.live || !["queued", "starting", "running", "stopping"].includes(detail.session.status)) {
      stopDetailPolling();
      refreshSessions().catch(() => {});
    }
  } catch (error) {
    console.warn("Detail poll failed:", error);
  } finally {
    detailPollInFlight = false;
  }
}

export function startDetailPolling(sessionId) {
  if (!sessionId) return;
  if (detailPollSessionId === sessionId && detailPollTimer) {
    return;
  }
  stopDetailPolling();
  detailPollSessionId = sessionId;
  void pollSelectedSessionDetail();
  detailPollTimer = window.setInterval(() => {
    void pollSelectedSessionDetail();
  }, 3000);
}

// ---------------------------------------------------------------------------
// Page exit: stop session
// ---------------------------------------------------------------------------

export function sendStopOnPageExit() {
  const sessionId = isLiveCollectingSession(state.detail) ? state.detail.session.id : null;
  if (!sessionId || pageExitStopSessionId === sessionId) return;
  pageExitStopSessionId = sessionId;
  stopSessionHeartbeat();
  const url = `/api/sessions/${sessionId}/stop`;
  let sent = false;
  if (navigator.sendBeacon) {
    try {
      sent = navigator.sendBeacon(url, "");
    } catch (_error) {
      sent = false;
    }
  }
  if (!sent) {
    fetch(url, {
      method: "POST",
      keepalive: true,
    }).catch(() => {});
  }
}

// ---------------------------------------------------------------------------
// Live data mutations
// ---------------------------------------------------------------------------

export function upsertMetric(detail, event) {
  detail.metrics ||= {};
  detail.metrics[event.metric_name] ||= [];
  detail.metrics[event.metric_name].push({
    ts: event.ts,
    value: event.value,
    unit: event.unit,
    payload: event.payload,
  });
  if (event.metric_name !== "app_energy_impact" && detail.metrics[event.metric_name].length > MAX_LIVE_POINTS_PER_METRIC) {
    detail.metrics[event.metric_name] = detail.metrics[event.metric_name].slice(-MAX_LIVE_POINTS_PER_METRIC);
  }
}

export function appendLog(detail, event) {
  detail.logs ||= [];
  detail.logs.push({
    ts: event.ts,
    source: event.source,
    level: event.level,
    message: event.message,
    payload: event.payload,
  });
  if (detail.logs.length > 500) {
    detail.logs = detail.logs.slice(-500);
  }
}

export function appendAlert(detail, event) {
  detail.alerts ||= [];
  detail.alerts.push({
    ts: event.ts,
    level: event.level,
    metric_name: event.metric_name,
    message: event.message,
    payload: event.payload,
  });
}

// ---------------------------------------------------------------------------
// Select session (WebSocket)
// ---------------------------------------------------------------------------

export async function selectSession(sessionId) {
  setHomeTab("sessions");
  state.frozen = false;
  state.stopping = null;
  stopDetailPolling();
  state.currentSessionId = sessionId;
  syncSelectedSessionCard();
  const detail = await api(`/api/sessions/${sessionId}`);
  renderDetail(detail);
  if (state.socket) {
    state.socket.close();
    state.socket = null;
  }
  const url = wsUrl(`/ws/sessions/${sessionId}`);
  state.socket = new WebSocket(url);
  state.socket.onmessage = (message) => {
    const event = JSON.parse(message.data);

    // snapshot 始终处理（首次连接时的全量快照）
    if (event.type === "snapshot") {
      if (!state.frozen) renderDetail(event.detail);
      return;
    }

    if (!state.detail || state.detail.session.id !== sessionId) return;

    // session.event 始终处理（状态变更不受 frozen 影响）
    if (event.type === "session.event") {
      // pid-changed 不是真正的状态变更，只更新 PID 显示
      if (event.status === "pid-changed") {
        if (event.payload && event.payload.pid) {
          state.detail.session.pid = event.payload.pid;
        }
        renderSummary(state.detail);
        return;
      }

      // pid-lost: 目标应用已退出，进程级指标暂停
      if (event.status === "pid-lost") {
        state.detail.session.pid = null;
        renderSummary(state.detail);
        return;
      }

      state.detail.session.status = event.status;
      if (event.payload && event.payload.pid) {
        state.detail.session.pid = event.payload.pid;
      }
      // 收到终态：清理停止标志，关闭 WebSocket，做最终渲染
      if (["finished", "error"].includes(event.status)) {
        state.stopping = null;
        state.frozen = false;
        setCollectionLock(false);
        stopDetailPolling();
        if (state.socket) {
          state.socket.close();
          state.socket = null;
        }
        api(`/api/sessions/${sessionId}`)
          .then((detail) => {
            if (state.currentSessionId === sessionId) {
              renderDetail(detail);
            }
          })
          .catch(() => renderDetail(state.detail));
        refreshSessions().catch(() => {});
      } else {
        setCollectionLock(["queued", "starting", "running"].includes(event.status) && state.stopping !== sessionId);
        renderSummary(state.detail);
        refreshSessions().catch(() => {});
      }
      return;
    }

    // frozen 状态下跳过所有实时数据更新
    if (state.frozen) return;

    if (event.type === "metric.sample") {
      upsertMetric(state.detail, event);
      renderSummary(state.detail);
      renderCharts(state.detail);
    } else if (event.type === "log.event") {
      appendLog(state.detail, event);
      renderLogs(state.detail);
    } else if (event.type === "alert.event") {
      appendAlert(state.detail, event);
      renderAlerts(state.detail);
    }
  };
}

// ---------------------------------------------------------------------------
// Start / stop / compare sessions
// ---------------------------------------------------------------------------

async function startSession(event) {
  event?.preventDefault();
  state.frozen = false;
  state.stopping = null;
  if (!els.deviceSelect.value) {
    throw new Error("请先选择设备");
  }
  const selectedMetrics = metricCheckboxes();
  const thresholds = {};
  const cpuThreshold = readNonNegativeThreshold(els.thresholdCpu, "CPU 告警阈值");
  const memoryThreshold = readNonNegativeThreshold(els.thresholdMemory, "内存告警阈值（MB）");
  const tempThreshold = readNonNegativeThreshold(els.thresholdTemp, "设备电池温度告警阈值（℃）");
  if (cpuThreshold !== null) thresholds.cpu_usage = cpuThreshold;
  if (memoryThreshold !== null) thresholds.phys_footprint_mb = memoryThreshold;
  if (tempThreshold !== null) thresholds.battery_temp_c = tempThreshold;

  const payload = {
    device_udid: els.deviceSelect.value,
    bundle_id: els.bundleSelect.value || null,
    session_name: els.sessionName.value || null,
    metrics: selectedMetrics,
    duration_sec: els.durationSec.value ? Number(els.durationSec.value) : null,
    thresholds,
  };
  setCollectionLock(true);
  try {
    const created = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    await refreshSessions();
    await selectSession(created.id);
  } catch (error) {
    setCollectionLock(false);
    throw error;
  }
}

export async function handleSessionAction(event) {
  event?.preventDefault();
  const action = sessionActionState();
  if (action.mode === "stop") {
    await stopCurrentSession();
    return;
  }
  if (action.mode === "stopping") {
    return;
  }
  await startSession();
}

export async function stopCurrentSession() {
  if (!state.currentSessionId) return;
  const sessionId = state.currentSessionId;

  // 1. 立即冻结：停止所有实时数据更新
  state.stopping = sessionId;
  state.frozen = true;
  setCollectionLock(false);

  // 2. 立即关闭 WebSocket，杜绝后续消息引发连锁请求
  if (state.socket) {
    state.socket.close();
    state.socket = null;
  }

  // 3. 立即更新按钮和状态显示
  syncSessionActionButton();
  if (state.detail && state.detail.session && state.detail.session.id === sessionId) {
    state.detail.session.status = "stopping";
    renderSummary(state.detail);
  }

  // 4. 发送停止请求（带重试）
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      await api(`/api/sessions/${sessionId}/stop`, { method: "POST" });
      break;
    } catch (e) {
      console.warn(`Stop request attempt ${attempt + 1} failed:`, e);
      if (attempt < 2) await new Promise((r) => setTimeout(r, 500));
    }
  }

  // 5. 轻量级轮询：只查询单个 session 状态，不刷新 session 列表
  for (let attempt = 0; attempt < 20; attempt++) {
    await new Promise((resolve) => setTimeout(resolve, 500));
    try {
      const detail = await api(`/api/sessions/${sessionId}`);
      // 只更新 summary 区域的状态显示
      if (state.detail && state.detail.session) {
        state.detail.session.status = detail.session.status;
      }
      renderSummary(state.detail || detail);

      if (!["queued", "starting", "running", "stopping"].includes(detail.session.status)) {
        // 到达终态：解冻，做一次完整渲染
        state.stopping = null;
        state.frozen = false;
        renderDetail(detail);
        refreshSessions().catch(() => {});
        return;
      }
    } catch (e) {
      // 请求失败时静默继续，不中断轮询
      console.warn("Poll attempt failed:", e);
    }
  }

  // 6. 超时：强制恢复页面可操作状态
  state.stopping = null;
  state.frozen = false;
  try {
    const detail = await api(`/api/sessions/${sessionId}`);
    renderDetail(detail);
  } catch (_e) {
    // 即使最终请求也失败，也要恢复界面
    if (state.detail) renderDetail(state.detail);
    else syncSessionActionButton();
  }
  refreshSessions().catch(() => {});
}

export async function compareSessions() {
  if (state.socket) {
    state.socket.close();
    state.socket = null;
  }
  setCollectionLock(false);
  stopSessionHeartbeat();
  stopDetailPolling();
  setHomeTab("compare");
  state.currentSessionId = null;
  state.detail = null;
  state.frozen = false;
  state.stopping = null;
  syncSelectedSessionCard();
  syncSessionActionButton();

  if (!els.compareLeft.value || !els.compareRight.value) {
    renderCompareDetail({ left: null, right: null, diff: {} });
    setEmpty(els.compareResult, "请选择两个已结束会话");
    return;
  }
  const result = await api(`/api/compare?left=${encodeURIComponent(els.compareLeft.value)}&right=${encodeURIComponent(els.compareRight.value)}`);
  renderCompareDetail(result);
}

// ---------------------------------------------------------------------------
// Data loading
// ---------------------------------------------------------------------------

export async function refreshDevices() {
  const selectedDevice = els.deviceSelect.value;
  const selectedBundle = els.bundleSelect.value;
  state.devices = await api("/api/devices");
  renderDevices();
  if (state.devices.length) {
    const nextDevice =
      state.devices.find((device) => device.udid === selectedDevice)?.udid || state.devices[0].udid;
    setDeviceValue(nextDevice, { close: false });
    await loadApps(nextDevice, nextDevice === selectedDevice ? selectedBundle : "");
  }
}

export async function refreshNodes() {
  if (!SHOW_NODES) return;
  state.nodes = await api("/api/nodes");
  renderNodes();
}

export async function refreshSessions() {
  state.sessions = await api("/api/sessions");
  renderSessions();
}

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

export async function boot() {
  const tasks = [refreshSessions()];
  if (COLLECTION_ENABLED) {
    tasks.unshift(refreshDevices());
  }
  if (SHOW_NODES) {
    tasks.push(refreshNodes());
  }
  await Promise.all(tasks);
}
