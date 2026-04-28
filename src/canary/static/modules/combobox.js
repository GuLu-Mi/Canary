import { state } from "./state.js";
import { els } from "./dom.js";
import { api } from "./api.js";
import { escapeHtml, normalizeSearchTerm, setActiveListOption, resetListViewport } from "./utils.js";

// ---------------------------------------------------------------------------
// Device combobox
// ---------------------------------------------------------------------------

function deviceOptionLabel(device) {
  if (!device) return "先选择设备";
  const version = device.product_version ? `iOS ${device.product_version}` : "";
  return [device.name || device.udid, version].filter(Boolean).join(" · ");
}

function deviceTriggerLabel(device) {
  if (!device) return "先选择设备";
  return device.name || device.udid || "未命名设备";
}

function deviceOptionMeta(device) {
  return [device.product_type || "-", device.product_version ? `iOS ${device.product_version}` : "-", device.connection_type || "-"]
    .filter(Boolean)
    .join(" · ");
}

export function currentDeviceOption() {
  return state.devices.find((device) => device.udid === els.deviceSelect.value) || null;
}

function deviceOptionMarkup(device, selectedValue) {
  const isSelected = selectedValue === device.udid;
  return `
    <button
      type="button"
      class="search-select-option${isSelected ? " selected" : ""}"
      data-udid="${escapeHtml(device.udid)}"
      aria-selected="${isSelected ? "true" : "false"}"
      title="${escapeHtml(deviceOptionLabel(device))}"
    >
      <span class="title">${escapeHtml(device.name || device.udid || "未命名设备")}</span>
      <span class="meta">${escapeHtml(deviceOptionMeta(device))}</span>
    </button>
  `;
}

export function deviceOptionNodes() {
  return Array.from(els.deviceOptions.querySelectorAll(".search-select-option[data-udid]"));
}

function syncDeviceActiveOption() {
  const nodes = deviceOptionNodes();
  if (!nodes.length) {
    state.deviceActiveIndex = -1;
    return;
  }
  const selectedIndex = nodes.findIndex((node) => node.getAttribute("data-udid") === els.deviceSelect.value);
  setActiveListOption(nodes, selectedIndex >= 0 ? selectedIndex : 0, "deviceActiveIndex", { scroll: false });
}

export function renderDeviceTrigger() {
  const selected = currentDeviceOption();
  els.deviceTrigger.disabled = !state.devices.length;
  els.deviceTriggerText.textContent = selected ? deviceTriggerLabel(selected) : "先选择设备";
  els.deviceTrigger.title = selected ? deviceOptionLabel(selected) : "先选择设备";
  els.deviceTrigger.classList.toggle("is-placeholder", !selected);
}

export function renderDeviceOptions() {
  if (!state.devices.length) {
    els.deviceOptions.innerHTML = `<div class="search-select-empty">当前没有连接设备</div>`;
    state.deviceActiveIndex = -1;
    return;
  }
  els.deviceOptions.innerHTML = state.devices.map((device) => deviceOptionMarkup(device, els.deviceSelect.value)).join("");
  syncDeviceActiveOption();
}

export function closeDeviceDropdown() {
  state.deviceDropdownOpen = false;
  els.devicePanel.hidden = true;
  els.deviceTrigger.setAttribute("aria-expanded", "false");
  els.deviceCombobox.classList.remove("open");
  renderDeviceOptions();
}

export function openDeviceDropdown() {
  if (els.deviceTrigger.disabled) return;
  closeBundleDropdown();
  state.deviceDropdownOpen = true;
  els.devicePanel.hidden = false;
  els.deviceTrigger.setAttribute("aria-expanded", "true");
  els.deviceCombobox.classList.add("open");
  renderDeviceOptions();
  resetListViewport(els.deviceOptions);
  setActiveListOption(deviceOptionNodes(), 0, "deviceActiveIndex", { scroll: false });
}

export function setDeviceValue(udid, { close = true } = {}) {
  els.deviceSelect.value = udid || "";
  renderDeviceTrigger();
  renderDeviceOptions();
  if (close) {
    closeDeviceDropdown();
  }
}

export async function chooseDevice(udid) {
  if (!udid) return;
  const previousDevice = els.deviceSelect.value;
  const previousBundle = els.bundleSelect.value;
  setDeviceValue(udid);
  await loadApps(udid, udid === previousDevice ? previousBundle : "");
}

// ---------------------------------------------------------------------------
// Bundle combobox
// ---------------------------------------------------------------------------

export function bundleOptionLabel(app) {
  if (!app) return "仅采集设备级指标";
  if (!app.bundle_id) return app.name || "仅采集设备级指标";
  if (!app.name || app.name === app.bundle_id) return app.bundle_id;
  return `${app.name} (${app.bundle_id})`;
}

function bundleTriggerLabel(app) {
  if (!app) return "仅采集设备级指标";
  if (!app.bundle_id) return "仅采集设备级指标";
  return app.name && app.name !== app.bundle_id ? app.name : app.bundle_id;
}

export function currentBundleOption() {
  if (!els.bundleSelect.value) {
    return {
      bundle_id: "",
      name: "仅采集设备级指标",
    };
  }
  return (
    state.apps.find((app) => app.bundle_id === els.bundleSelect.value) || {
      bundle_id: els.bundleSelect.value,
      name: els.bundleSelect.value,
    }
  );
}

export function renderBundleTrigger() {
  const hasDevices = state.devices.length > 0;
  const selected = currentBundleOption();
  els.bundleTrigger.disabled = !hasDevices;
  els.bundleTriggerText.textContent = hasDevices ? bundleTriggerLabel(selected) : "先选择设备";
  els.bundleTrigger.title = hasDevices ? bundleOptionLabel(selected) : "先选择设备";
  els.bundleTrigger.classList.toggle("is-placeholder", !els.bundleSelect.value || !hasDevices);
}

function bundleSearchResults() {
  const keyword = normalizeSearchTerm(els.bundleSearch.value);
  if (!keyword) return state.apps;
  return state.apps.filter((app) => normalizeSearchTerm(`${app.name || ""} ${app.bundle_id || ""}`).includes(keyword));
}

function bundleOptionMarkup(app, selectedValue) {
  const isDefault = !app.bundle_id;
  const isSelected = selectedValue === (app.bundle_id || "");
  const meta = isDefault ? "不绑定单个应用进程" : app.bundle_id;
  return `
    <button
      type="button"
      class="search-select-option${isSelected ? " selected" : ""}"
      data-bundle-id="${escapeHtml(app.bundle_id || "")}"
      aria-selected="${isSelected ? "true" : "false"}"
      title="${escapeHtml(bundleOptionLabel(app))}"
    >
      <span class="title">${escapeHtml(app.name || "未命名应用")}</span>
      <span class="meta">${escapeHtml(meta)}</span>
    </button>
  `;
}

export function bundleOptionNodes() {
  return Array.from(els.bundleOptions.querySelectorAll(".search-select-option[data-bundle-id]"));
}

function syncBundleActiveOption() {
  const nodes = bundleOptionNodes();
  if (!nodes.length) {
    state.bundleActiveIndex = -1;
    return;
  }
  const keyword = normalizeSearchTerm(els.bundleSearch.value);
  const selectedIndex = nodes.findIndex((node) => node.getAttribute("data-bundle-id") === (els.bundleSelect.value || ""));
  const nextIndex = keyword ? 0 : selectedIndex >= 0 ? selectedIndex : 0;
  setActiveListOption(nodes, nextIndex, "bundleActiveIndex", { scroll: false });
}

export function renderBundleOptions() {
  const selectedValue = els.bundleSelect.value || "";
  const keyword = normalizeSearchTerm(els.bundleSearch.value);
  const options = [];

  if (!keyword) {
    options.push(
      bundleOptionMarkup(
        {
          bundle_id: "",
          name: "仅采集设备级指标",
        },
        selectedValue
      )
    );
  }

  if (state.bundleLoading) {
    options.push(`<div class="search-select-empty">应用列表加载中...</div>`);
  } else if (state.bundleLoadError) {
    options.push(`<div class="search-select-empty">应用列表加载失败，请稍后重试或仅采集设备级指标</div>`);
  } else {
    const matches = bundleSearchResults();
    if (matches.length) {
      options.push(matches.map((app) => bundleOptionMarkup(app, selectedValue)).join(""));
    } else if (state.apps.length) {
      options.push(`<div class="search-select-empty">没有找到匹配的应用</div>`);
    } else {
      options.push(`<div class="search-select-empty">当前设备没有可选应用</div>`);
    }
  }

  els.bundleOptions.innerHTML = options.join("");
  syncBundleActiveOption();
}

export function closeBundleDropdown({ resetSearch = true } = {}) {
  state.bundleDropdownOpen = false;
  els.bundlePanel.hidden = true;
  els.bundleTrigger.setAttribute("aria-expanded", "false");
  els.bundleCombobox.classList.remove("open");
  if (resetSearch) {
    els.bundleSearch.value = "";
  }
  renderBundleOptions();
}

export function openBundleDropdown() {
  if (els.bundleTrigger.disabled) return;
  closeDeviceDropdown();
  state.bundleDropdownOpen = true;
  els.bundlePanel.hidden = false;
  els.bundleTrigger.setAttribute("aria-expanded", "true");
  els.bundleCombobox.classList.add("open");
  renderBundleOptions();
  resetListViewport(els.bundleOptions);
  setActiveListOption(bundleOptionNodes(), 0, "bundleActiveIndex", { scroll: false });
  requestAnimationFrame(() => {
    els.bundleSearch.focus();
    els.bundleSearch.select();
  });
}

export function setBundleValue(bundleId, { close = true } = {}) {
  els.bundleSelect.value = bundleId || "";
  renderBundleTrigger();
  if (close) {
    closeBundleDropdown();
  } else {
    els.bundleSearch.value = "";
    renderBundleOptions();
  }
}

// ---------------------------------------------------------------------------
// Load apps (tightly coupled with bundle combobox)
// ---------------------------------------------------------------------------

export async function loadApps(udid, preferredBundleId = "") {
  const requestToken = ++state.appLoadToken;
  state.apps = [];
  state.bundleLoadError = false;
  if (!udid) {
    state.bundleLoading = false;
    setBundleValue("", { close: false });
    return;
  }
  state.bundleLoading = true;
  setBundleValue("", { close: false });
  try {
    const apps = await api(`/api/devices/${udid}/apps`);
    if (requestToken !== state.appLoadToken) return;
    state.apps = apps;
    state.bundleLoading = false;
    if (preferredBundleId && apps.some((app) => app.bundle_id === preferredBundleId)) {
      setBundleValue(preferredBundleId, { close: false });
    } else {
      renderBundleTrigger();
      renderBundleOptions();
    }
  } catch (error) {
    if (requestToken !== state.appLoadToken) return;
    state.bundleLoading = false;
    state.bundleLoadError = true;
    renderBundleTrigger();
    renderBundleOptions();
  }
}
