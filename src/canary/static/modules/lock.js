import { state } from "./state.js";
import { els } from "./dom.js";
import { showToast } from "./toast.js";
import { closeDeviceDropdown, closeBundleDropdown } from "./combobox.js";
import { syncDetailNavigation } from "./render.js";

function collectionLockTargets() {
  return [
    els.refreshDevicesBtn,
    els.deviceTrigger,
    els.bundleTrigger,
    els.sessionName,
    els.durationSec,
    els.thresholdCpu,
    els.thresholdMemory,
    els.thresholdTemp,
    els.reportTabBtn,
    els.compareTabBtn,
    els.compareLeft,
    els.compareRight,
    els.compareBtn,
    ...document.querySelectorAll(".metric-picker label"),
    ...document.querySelectorAll(".metric-picker input"),
    ...document.querySelectorAll("#session-list .session-card"),
    ...document.querySelectorAll(".session-list-actions a"),
  ].filter(Boolean);
}

export function syncCollectionLock() {
  const locked = !!state.collectionLocked;
  if (locked) {
    closeDeviceDropdown();
    closeBundleDropdown();
  }
  collectionLockTargets().forEach((node) => {
    node.classList.toggle("interaction-locked", locked);
    if (locked) {
      node.setAttribute("data-collection-locked", "true");
      node.setAttribute("aria-disabled", "true");
    } else {
      node.removeAttribute("data-collection-locked");
      node.removeAttribute("aria-disabled");
    }
  });
}

export function setCollectionLock(locked) {
  state.collectionLocked = !!locked;
  syncCollectionLock();
  syncDetailNavigation(state.detail);
}

function lockedInteractionTarget(target) {
  if (!(target instanceof Element) || !state.collectionLocked) return null;
  return target.closest("[data-collection-locked='true']");
}

export function handleLockedPointerDown(event) {
  const target = lockedInteractionTarget(event.target);
  if (!target) return;
  event.preventDefault();
  event.stopPropagation();
  showToast("先停止采集再继续操作");
}

export function handleLockedClick(event) {
  const target = lockedInteractionTarget(event.target);
  if (!target) return;
  event.preventDefault();
  event.stopPropagation();
}

export function handleLockedKeydown(event) {
  const target = lockedInteractionTarget(event.target);
  if (!target) return;
  if (event.key === "Tab") return;
  event.preventDefault();
  event.stopPropagation();
  showToast("先停止采集再继续操作");
}
