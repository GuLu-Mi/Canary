import { state, APP_STATE, SHOW_NODES } from "./state.js";
import { els } from "./dom.js";
import { escapeHtml, statusLabel, setEmpty, formatSummary } from "./utils.js";
import { renderCharts } from "./chart.js";
import { CHART_DEFINITIONS, isHiddenMetric, prettyMetricName } from "./chart.js";
import {
  closeDeviceDropdown, closeBundleDropdown,
  setDeviceValue, setBundleValue,
  renderDeviceTrigger, renderDeviceOptions, renderBundleTrigger,
} from "./combobox.js";
import { setCollectionLock, syncCollectionLock } from "./lock.js";
import { startDetailPolling, stopDetailPolling, syncSessionHeartbeat, stopSessionHeartbeat, selectSession } from "./session.js";

// ---------------------------------------------------------------------------
// Render: devices / nodes
// ---------------------------------------------------------------------------

export function renderDevices() {
  if (!state.devices.length) {
    setEmpty(els.deviceCards, "暂无可用设备");
    closeBundleDropdown();
    closeDeviceDropdown();
    setDeviceValue("", { close: false });
    setBundleValue("", { close: false });
    return;
  }
  els.deviceCards.innerHTML = state.devices
    .map(
      (device) => `
        <article class="device-card">
          <div class="title">${escapeHtml(device.name)}</div>
          <div class="meta">${escapeHtml(device.product_type || "-")} · iOS ${escapeHtml(device.product_version || "-")} · ${escapeHtml(device.connection_type || "-")}</div>
          <div class="meta">${escapeHtml(device.udid)}</div>
        </article>
      `
    )
    .join("");
  renderDeviceTrigger();
  renderDeviceOptions();
  renderBundleTrigger();
}

export function renderNodes() {
  if (!SHOW_NODES) return;
  if (!state.nodes.length) {
    setEmpty(els.nodeList, "还没有采集节点上报心跳");
    return;
  }
  els.nodeList.innerHTML = state.nodes
    .map(
      (node) => `
        <article class="device-card">
          <div class="title">${escapeHtml(node.node_name || node.node_id || "未命名节点")}</div>
          <div class="meta">${escapeHtml(node.host_name || "-")} · ${escapeHtml(node.adapter_mode || "-")} · ${escapeHtml(node.role || "-")}</div>
          <div class="meta">设备数 ${escapeHtml(node.device_count || 0)} · 活跃会话 ${escapeHtml(node.running_session_count || 0)} · 最近心跳 ${escapeHtml(node.last_seen_at || "-")}</div>
        </article>
      `
    )
    .join("");
}

// ---------------------------------------------------------------------------
// Render: sessions list
// ---------------------------------------------------------------------------

export function renderSessions() {
  const selectedCompareLeft = els.compareLeft.value;
  const selectedCompareRight = els.compareRight.value;
  if (!state.sessions.length) {
    setEmpty(els.sessionList, "还没有采集报告，先启动一个实时采集任务");
  } else {
    const recentSessions = state.sessions.slice(0, 10);
    els.sessionList.innerHTML = recentSessions
      .map(
        (session) => `
          <article class="session-card" data-session-id="${session.id}">
            <div class="title">${escapeHtml(session.session_name)}</div>
            <div class="meta">${escapeHtml(session.node_name || APP_STATE.node_name || "-")} · ${escapeHtml(session.device_udid)} · ${escapeHtml(session.bundle_id || "仅设备级采集")}</div>
            <div class="meta">
              <span class="status-pill">${escapeHtml(statusLabel(session.status))}</span>
              ${
                session.status === "running"
                  ? ""
                  : `<span>采样点: ${escapeHtml(session.sample_count || 0)}</span>`
              }
            </div>
          </article>
        `
      )
      .join("");
    Array.from(document.querySelectorAll("#session-list .session-card")).forEach((card) => {
      card.addEventListener("click", () => selectSession(card.dataset.sessionId));
    });
    syncSelectedSessionCard();
  }

  const completed = state.sessions.filter((session) => session.status === "finished" || session.status === "error");
  const options = ['<option value="">选择会话</option>']
    .concat(
      completed.map(
        (session) => `<option value="${session.id}">${escapeHtml(session.session_name)} (${escapeHtml(statusLabel(session.status))})</option>`
      )
    )
    .join("");
  els.compareLeft.innerHTML = options;
  els.compareRight.innerHTML = options;
  if (completed.some((session) => session.id === selectedCompareLeft)) {
    els.compareLeft.value = selectedCompareLeft;
  }
  if (completed.some((session) => session.id === selectedCompareRight)) {
    els.compareRight.value = selectedCompareRight;
  }
  syncCollectionLock();
}

export function syncSelectedSessionCard() {
  Array.from(document.querySelectorAll("#session-list .session-card")).forEach((card) => {
    card.classList.toggle("is-active", card.dataset.sessionId === state.currentSessionId);
  });
}

// ---------------------------------------------------------------------------
// Home tabs & detail layout
// ---------------------------------------------------------------------------

export function setHomeTab(tab) {
  state.homeTab = tab === "compare" ? "compare" : "sessions";
  const showSessions = state.homeTab === "sessions";
  els.reportTabBtn.classList.toggle("is-active", showSessions);
  els.reportTabBtn.setAttribute("aria-selected", showSessions ? "true" : "false");
  els.compareTabBtn.classList.toggle("is-active", !showSessions);
  els.compareTabBtn.setAttribute("aria-selected", !showSessions ? "true" : "false");
  els.sessionsTabPanel.hidden = !showSessions;
  els.compareTabPanel.hidden = showSessions;
}

export function syncDetailLayout() {
  const isCompare = state.detailMode === "compare";
  els.detailTitle.textContent = isCompare ? "会话对比" : "实时详情";
  els.sessionDetailView.hidden = isCompare;
  els.compareDetailView.hidden = !isCompare;
}

export function syncDetailNavigation(detail = state.detail) {
  const hasSessionDetail = state.detailMode === "session" && !!detail?.session;
  const hasActiveDetail = state.detailMode !== "home";
  const hideSessionActions = hasSessionDetail && state.collectionLocked;
  els.backHomeBtn.hidden = !hasActiveDetail || hideSessionActions;
  els.reportLink.hidden = !hasSessionDetail || hideSessionActions;
  els.reportLink.href = hasSessionDetail ? `/reports/${detail.session.id}` : "#";
}

export function syncHomeHints() {
  const hasDetail = state.detailMode !== "home";
  [els.chartHint, els.alertsHint, els.logsHint].forEach((hint) => {
    if (hint) {
      hint.hidden = hasDetail;
    }
  });
}

// ---------------------------------------------------------------------------
// Summary & action button
// ---------------------------------------------------------------------------

export function statCard(label, value, sub = "", options = {}) {
  const valueClass = options.valueClass ? ` ${options.valueClass}` : "";
  const subClass = options.subClass ? ` ${options.subClass}` : "";
  const labelText = escapeHtml(label);
  const valueText = escapeHtml(value);
  const subText = escapeHtml(sub);
  return `
    <div class="summary-card">
      <div class="label has-tooltip" data-tooltip="${labelText}"><span class="summary-card-text">${labelText}</span></div>
      <div class="value${valueClass} has-tooltip" data-tooltip="${valueText}"><span class="summary-card-text">${valueText}</span></div>
      <div class="sub${subClass} has-tooltip" data-tooltip="${subText}"><span class="summary-card-text">${subText}</span></div>
    </div>
  `;
}

export function renderSummary(detail) {
  const session = detail.session;
  const summary = detail.summary || {};
  const cumulativeEnergyPoints = ((detail.metrics || {}).app_energy_impact || []).filter((point) => Number.isFinite(Number(point.value)));
  const cumulativeEnergyValue = cumulativeEnergyPoints.length ? Number(cumulativeEnergyPoints[cumulativeEnergyPoints.length - 1].value) : null;
  const showCumulativeEnergy = ["finished", "error"].includes(session.status);
  const cards = [
    statCard("状态", statusLabel(session.status), session.bundle_id || "仅设备级采集"),
    statCard("PID", session.pid || "-", `${session.node_name || APP_STATE.node_name || "-"} · ${session.device_udid}`),
    statCard("CPU 平均值", formatSummary(summary.cpu_usage?.avg, "%"), `峰值 ${formatSummary(summary.cpu_usage?.max, "%")}`),
    statCard(
      "物理内存均值",
      formatSummary(summary.phys_footprint_mb?.avg, "MB"),
      `峰值 ${formatSummary(summary.phys_footprint_mb?.max, "MB")}`
    ),
    statCard(
      "网络均值",
      formatSummary(summary.app_network_kbps?.avg, "KB/s"),
      `峰值 ${formatSummary(summary.app_network_kbps?.max, "KB/s")}`
    ),
    statCard("屏幕帧率", formatSummary(summary.app_fps?.avg, "FPS"), `峰值 ${formatSummary(summary.app_fps?.max, "FPS")}`),
    statCard("应用累计耗电", showCumulativeEnergy ? formatSummary(cumulativeEnergyValue ?? summary.app_energy_impact?.max, "分") : "-", showCumulativeEnergy ? "累计总量" : "等待结束"),
    statCard("电池温度", formatSummary(summary.battery_temp_c?.avg, "℃"), `峰值 ${formatSummary(summary.battery_temp_c?.max, "℃")}`),
  ];
  els.sessionSummary.innerHTML = cards.join("");
  syncSessionActionButton(detail);
  syncDetailNavigation(detail);
  syncSessionHeartbeat(detail);
}

export function sessionActionState(detail = state.detail) {
  const session = detail?.session || null;
  const isStopping = !!session && state.stopping === session.id;
  const canStop = !isStopping && !!session && ["queued", "starting", "running"].includes(session.status);
  const shouldStop = canStop || (!!session && (session.status === "stopping" || isStopping));
  if (!shouldStop) {
    return { mode: "start", disabled: false };
  }
  if (isStopping || session.status === "stopping") {
    return { mode: "stopping", disabled: true };
  }
  return { mode: "stop", disabled: false };
}

export function syncSessionActionButton(detail = state.detail) {
  const action = sessionActionState(detail);
  if (action.mode === "stop") {
    els.sessionActionBtn.textContent = "停止";
  } else if (action.mode === "stopping") {
    els.sessionActionBtn.textContent = "停止中...";
  } else {
    els.sessionActionBtn.textContent = "开始采集";
  }
  els.sessionActionBtn.disabled = action.disabled;
}

// ---------------------------------------------------------------------------
// Render: logs & alerts
// ---------------------------------------------------------------------------

export function renderLogs(detail) {
  const logs = detail.logs || [];
  if (!logs.length) {
    setEmpty(els.logs, "暂无日志");
    return;
  }
  els.logs.innerHTML = logs
    .slice(-200)
    .map((log) => `<div class="log-line">${escapeHtml(log.ts)} [${escapeHtml(log.source)}] ${escapeHtml(log.message)}</div>`)
    .join("");
  els.logs.scrollTop = els.logs.scrollHeight;
}

export function renderAlerts(detail) {
  const alerts = detail.alerts || [];
  if (!alerts.length) {
    setEmpty(els.alerts, "没有告警");
    return;
  }
  els.alerts.innerHTML = alerts
    .map(
      (alert) => `
        <div class="detail-item">
          <div class="title">${escapeHtml(alert.metric_name)}</div>
          <div class="meta">${escapeHtml(alert.ts)}</div>
          <div class="meta">${escapeHtml(alert.message)}</div>
        </div>
      `
    )
    .join("");
}

// ---------------------------------------------------------------------------
// Render: detail view (session / compare)
// ---------------------------------------------------------------------------

export function renderDetail(detail) {
  state.detail = detail;
  state.compareDetail = null;
  state.detailMode = "session";
  setCollectionLock(detail.live && ["queued", "starting", "running"].includes(detail.session.status) && state.stopping !== detail.session.id);
  syncDetailLayout();
  syncHomeHints();
  syncDetailNavigation(detail);
  renderSummary(detail);

  // frozen 状态下只更新 summary 和按钮，跳过 chart/log/alert
  if (!state.frozen) {
    renderCharts(detail);
    renderLogs(detail);
    renderAlerts(detail);
  }

  const session = detail.session;
  els.reportLink.href = session ? `/reports/${session.id}` : "#";
  if (detail.live && ["queued", "starting", "running", "stopping"].includes(session.status)) {
    startDetailPolling(session.id);
  } else {
    stopDetailPolling();
  }
}

export function renderCompareDetail(result) {
  state.detail = null;
  state.compareDetail = result;
  state.detailMode = "compare";
  setCollectionLock(false);
  stopSessionHeartbeat();
  stopDetailPolling();
  syncDetailLayout();
  syncHomeHints();
  syncDetailNavigation(null);
  syncSessionActionButton();

  const leftSession = result.left || {};
  const rightSession = result.right || {};
  const compareSessionMeta = (session) =>
    session && session.id
      ? `${statusLabel(session.status)} · ${session.bundle_id || "仅设备级采集"}`
      : "请选择会话";
  const compareSessionTitle = (session) => session.session_name || session.id || "-";
  els.compareSummary.innerHTML = [
    statCard("左侧会话", compareSessionTitle(leftSession), compareSessionMeta(leftSession), { valueClass: "is-wrap", subClass: "is-wrap" }),
    statCard("右侧会话", compareSessionTitle(rightSession), compareSessionMeta(rightSession), { valueClass: "is-wrap", subClass: "is-wrap" }),
    statCard("左侧采样点", leftSession.sample_count || 0, `${leftSession.node_name || "-"} · ${leftSession.device_udid || "-"}`),
    statCard("右侧采样点", rightSession.sample_count || 0, `${rightSession.node_name || "-"} · ${rightSession.device_udid || "-"}`),
  ].join("");

  const metrics = Object.entries(result.diff || {}).filter(([metricName]) => !isHiddenMetric(metricName));
  if (!metrics.length) {
    setEmpty(els.compareResult, "没有可比较的指标");
    return;
  }
  els.compareResult.innerHTML = metrics
    .map(
      ([metricName, item]) => {
        const unit = CHART_DEFINITIONS[metricName]?.unit || "";
        return `
        <div class="compare-item">
          <div class="title">${escapeHtml(prettyMetricName(metricName))}</div>
          <div class="meta">左侧平均值: ${formatSummary(item.left_avg, unit)}</div>
          <div class="meta">右侧平均值: ${formatSummary(item.right_avg, unit)}</div>
          <div class="meta">平均值差异（右 - 左）: ${formatSummary(item.avg_delta, unit)}</div>
          <div class="meta">峰值差异（右 - 左）: ${formatSummary(item.max_delta, unit)}</div>
        </div>
      `;
      }
    )
    .join("");
}

// ---------------------------------------------------------------------------
// Reset home view
// ---------------------------------------------------------------------------

export function resetHomeView() {
  state.currentSessionId = null;
  state.detail = null;
  state.compareDetail = null;
  state.detailMode = "home";
  state.frozen = false;
  state.stopping = null;
  setCollectionLock(false);
  stopSessionHeartbeat();
  stopDetailPolling();

  if (state.socket) {
    state.socket.close();
    state.socket = null;
  }

  setHomeTab("sessions");
  syncSelectedSessionCard();
  syncDetailLayout();
  syncSessionActionButton();
  syncDetailNavigation(null);
  syncHomeHints();
  els.sessionSummary.innerHTML = "";
  els.chartGrid.innerHTML = "";
  els.alerts.innerHTML = "";
  els.logs.innerHTML = "";
  els.compareSummary.innerHTML = "";
  els.compareResult.innerHTML = "";
}
