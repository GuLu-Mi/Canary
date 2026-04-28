import { state, SHOW_NODES, SESSION_HEARTBEAT_INTERVAL_MS } from "./modules/state.js";
import { els, thresholdInputs } from "./modules/dom.js";
import { api } from "./modules/api.js";
import { bindNonNegativeNumberInput, setActiveListOption, resetListViewport } from "./modules/utils.js";
import {
  closeDeviceDropdown, openDeviceDropdown, chooseDevice,
  closeBundleDropdown, openBundleDropdown, setBundleValue,
  deviceOptionNodes, bundleOptionNodes,
  renderBundleOptions,
} from "./modules/combobox.js";
import { syncCollectionLock, handleLockedPointerDown, handleLockedClick, handleLockedKeydown } from "./modules/lock.js";
import {
  setHomeTab, syncDetailLayout, syncSessionActionButton,
  syncDetailNavigation, syncHomeHints, resetHomeView,
} from "./modules/render.js";
import {
  syncSessionHeartbeat, sendStopOnPageExit,
  handleSessionAction, compareSessions,
  refreshDevices, refreshNodes, boot,
} from "./modules/session.js";

// ---------------------------------------------------------------------------
// Threshold input guards
// ---------------------------------------------------------------------------

thresholdInputs.forEach(bindNonNegativeNumberInput);

// ---------------------------------------------------------------------------
// Initial state sync
// ---------------------------------------------------------------------------

setHomeTab("sessions");
syncDetailLayout();
syncSessionActionButton();
syncDetailNavigation(null);
syncHomeHints();
syncCollectionLock();
syncSessionHeartbeat();

// ---------------------------------------------------------------------------
// Global event listeners
// ---------------------------------------------------------------------------

document.addEventListener("pointerdown", handleLockedPointerDown, true);
document.addEventListener("click", handleLockedClick, true);
document.addEventListener("keydown", handleLockedKeydown, true);
window.addEventListener("pagehide", sendStopOnPageExit);
window.addEventListener("beforeunload", sendStopOnPageExit);

// Home tabs
els.reportTabBtn.addEventListener("click", () => setHomeTab("sessions"));
els.compareTabBtn.addEventListener("click", () => setHomeTab("compare"));

// Form & action buttons
els.sessionForm.addEventListener("submit", (event) => handleSessionAction(event).catch((error) => alert(error.message)));
els.backHomeBtn.addEventListener("click", resetHomeView);
els.sessionActionBtn.addEventListener("click", (event) => handleSessionAction(event).catch((error) => alert(error.message)));
els.refreshDevicesBtn.addEventListener("click", () => refreshDevices().catch((error) => alert(error.message)));
els.refreshNodesBtn.addEventListener("click", () => refreshNodes().catch((error) => alert(error.message)));
els.startTunnelBtn.addEventListener("click", () => api("/api/tunnels/start", { method: "POST" }).catch((error) => alert(error.message)));
els.compareBtn.addEventListener("click", () => compareSessions().catch((error) => alert(error.message)));

// ---------------------------------------------------------------------------
// Device combobox events
// ---------------------------------------------------------------------------

els.deviceTrigger.addEventListener("click", () => {
  if (state.deviceDropdownOpen) {
    closeDeviceDropdown();
    return;
  }
  openDeviceDropdown();
});

els.deviceTrigger.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && state.deviceDropdownOpen) {
    event.preventDefault();
    closeDeviceDropdown();
    return;
  }
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (!state.deviceDropdownOpen) {
      openDeviceDropdown();
      const openedNodes = deviceOptionNodes();
      if (event.key === "ArrowUp" && openedNodes.length) {
        setActiveListOption(openedNodes, openedNodes.length - 1, "deviceActiveIndex", { scroll: false });
      }
      return;
    }
    const currentNodes = deviceOptionNodes();
    if (!currentNodes.length) return;
    const offset = event.key === "ArrowDown" ? 1 : -1;
    const nextIndex = state.deviceActiveIndex < 0 ? 0 : (state.deviceActiveIndex + offset + currentNodes.length) % currentNodes.length;
    setActiveListOption(currentNodes, nextIndex, "deviceActiveIndex");
    return;
  }
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    if (!state.deviceDropdownOpen) {
      openDeviceDropdown();
      return;
    }
    const currentNodes = deviceOptionNodes();
    const activeNode = currentNodes[state.deviceActiveIndex] || currentNodes[0];
    if (!activeNode) return;
    chooseDevice(activeNode.getAttribute("data-udid")).catch((error) => alert(error.message));
  }
});

els.deviceOptions.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const option = event.target.closest(".search-select-option[data-udid]");
  if (!option) return;
  chooseDevice(option.getAttribute("data-udid")).catch((error) => alert(error.message));
});

// ---------------------------------------------------------------------------
// Bundle combobox events
// ---------------------------------------------------------------------------

els.bundleTrigger.addEventListener("click", () => {
  if (state.bundleDropdownOpen) {
    closeBundleDropdown();
    return;
  }
  openBundleDropdown();
});

els.bundleSearch.addEventListener("input", () => {
  renderBundleOptions();
  resetListViewport(els.bundleOptions);
});

els.bundleSearch.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    event.preventDefault();
    closeBundleDropdown();
    els.bundleTrigger.focus();
    return;
  }
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    const nodes = bundleOptionNodes();
    if (!nodes.length) return;
    const offset = event.key === "ArrowDown" ? 1 : -1;
    const nextIndex = state.bundleActiveIndex < 0 ? 0 : (state.bundleActiveIndex + offset + nodes.length) % nodes.length;
    setActiveListOption(nodes, nextIndex, "bundleActiveIndex");
    return;
  }
  if (event.key === "Enter") {
    const nodes = bundleOptionNodes();
    const activeNode = nodes[state.bundleActiveIndex] || nodes[0];
    if (!activeNode) return;
    event.preventDefault();
    setBundleValue(activeNode.getAttribute("data-bundle-id"));
  }
});

els.bundleOptions.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const option = event.target.closest(".search-select-option[data-bundle-id]");
  if (!option) return;
  setBundleValue(option.getAttribute("data-bundle-id"));
});

// ---------------------------------------------------------------------------
// Close dropdowns on outside click
// ---------------------------------------------------------------------------

document.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  if (state.deviceDropdownOpen && !els.deviceCombobox.contains(event.target)) {
    closeDeviceDropdown();
  }
  if (state.bundleDropdownOpen && !els.bundleCombobox.contains(event.target)) {
    closeBundleDropdown();
  }
});

// ---------------------------------------------------------------------------
// Boot
// ---------------------------------------------------------------------------

boot()
  .then(() => {
    resetHomeView();
    if (SHOW_NODES) {
      window.setInterval(() => {
        refreshNodes().catch((error) => console.warn(error));
      }, Math.max(SESSION_HEARTBEAT_INTERVAL_MS, 15000));
    }
  })
  .catch((error) => {
    console.error(error);
    alert(error.message);
  });
