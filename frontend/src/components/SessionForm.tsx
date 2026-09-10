import type { ReactNode } from "react";
import type { AppInfo, DeviceInfo } from "../api/types";
import {
  guardNonNegativeNumberKey,
  sanitizeNonNegativeNumber,
} from "../lib/validation";
import { BundlePicker } from "./BundlePicker";
import { DevicePicker } from "./DevicePicker";

export const METRIC_OPTIONS = [
  { value: "cpu", label: "CPU" },
  { value: "memory", label: "内存" },
  { value: "network", label: "网络" },
  { value: "fps", label: "屏幕帧率" },
  { value: "battery", label: "耗电" },
] as const;

export type MetricOptionValue = (typeof METRIC_OPTIONS)[number]["value"];
export type SessionActionMode = "start" | "stop" | "stopping";

export function SessionForm({
  devices,
  apps,
  selectedDeviceUdid,
  selectedBundleId,
  sessionName,
  durationSec,
  thresholdCpu,
  thresholdMemory,
  thresholdTemp,
  selectedMetrics,
  bundleSearch,
  appsLoading,
  appsError,
  locked,
  notice,
  startBlockedReason,
  error,
  onDeviceChange,
  onBundleChange,
  onBundleSearchChange,
  onSessionNameChange,
  onDurationSecChange,
  onThresholdCpuChange,
  onThresholdMemoryChange,
  onThresholdTempChange,
  onMetricToggle,
  onAction,
}: {
  devices: DeviceInfo[];
  apps: AppInfo[];
  selectedDeviceUdid: string;
  selectedBundleId: string;
  sessionName: string;
  durationSec: string;
  thresholdCpu: string;
  thresholdMemory: string;
  thresholdTemp: string;
  selectedMetrics: MetricOptionValue[];
  bundleSearch: string;
  appsLoading: boolean;
  appsError: boolean;
  locked: boolean;
  notice?: ReactNode;
  startBlockedReason?: string;
  error?: string | null;
  onDeviceChange: (value: string) => void;
  onBundleChange: (value: string) => void;
  onBundleSearchChange: (value: string) => void;
  onSessionNameChange: (value: string) => void;
  onDurationSecChange: (value: string) => void;
  onThresholdCpuChange: (value: string) => void;
  onThresholdMemoryChange: (value: string) => void;
  onThresholdTempChange: (value: string) => void;
  onMetricToggle: (value: MetricOptionValue, checked: boolean) => void;
  onAction: () => void;
}) {
  const lockAttrs = locked
    ? {
        "data-collection-locked": "true",
        "aria-disabled": true,
      }
    : {};
  const lockedClass = locked ? " interaction-locked" : "";
  const buttonText = locked ? "正在准备…" : "开始采集";

  return (
    <form
      id="session-form"
      noValidate
      className="session-form"
      onSubmit={(event) => {
        event.preventDefault();
        onAction();
      }}
    >
      {notice}
      <div className="field-grid">
        <div className="field">
          <span>设备</span>
          <DevicePicker
            devices={devices}
            value={selectedDeviceUdid}
            locked={locked}
            onChange={onDeviceChange}
          />
        </div>
        <div className="field">
          <span>应用</span>
          <BundlePicker
            apps={apps}
            value={selectedBundleId}
            deviceSelected={Boolean(selectedDeviceUdid)}
            locked={locked}
            loading={appsLoading}
            error={appsError}
            search={bundleSearch}
            onSearchChange={onBundleSearchChange}
            onChange={onBundleChange}
          />
        </div>
        <label className={lockedClass} {...lockAttrs}>
          <span>会话名</span>
          <input
            id="session-name"
            type="text"
            placeholder="例如：5.7版本"
            value={sessionName}
            onChange={(event) => onSessionNameChange(event.target.value)}
          />
        </label>
        <label className={lockedClass} {...lockAttrs}>
          <span>持续时间（秒）</span>
          <input
            id="duration-sec"
            type="number"
            min="0"
            step="10"
            placeholder="0 表示手动停止"
            value={durationSec}
            onKeyDown={guardNonNegativeNumberKey}
            onChange={(event) =>
              onDurationSecChange(sanitizeNonNegativeNumber(event.target.value))
            }
          />
        </label>
      </div>

      <fieldset className="metric-fieldset">
        <legend>采集指标</legend>
        <div className="metric-picker">
          {METRIC_OPTIONS.map((metric) => (
            <label key={metric.value} className={lockedClass} {...lockAttrs}>
              <input
                type="checkbox"
                value={metric.value}
                checked={selectedMetrics.includes(metric.value)}
                onChange={(event) =>
                  onMetricToggle(metric.value, event.target.checked)
                }
              />
              {metric.label}
            </label>
          ))}
        </div>
      </fieldset>
      <details className="setup-advanced">
        <summary>高级设置 · 告警阈值</summary>
        <div className="field-grid threshold-grid">
          <label className={lockedClass} {...lockAttrs}>
            <span>CPU 告警阈值</span>
            <input
              id="threshold-cpu"
              type="number"
              step="5"
              min="0"
              max="100"
              placeholder="例如 70"
              value={thresholdCpu}
              onKeyDown={guardNonNegativeNumberKey}
              onChange={(event) =>
                onThresholdCpuChange(
                  sanitizeNonNegativeNumber(event.target.value, 100),
                )
              }
            />
          </label>
          <label className={lockedClass} {...lockAttrs}>
            <span>内存告警阈值（MB）</span>
            <input
              id="threshold-memory"
              type="number"
              step="50"
              min="0"
              placeholder="例如 900"
              value={thresholdMemory}
              onKeyDown={guardNonNegativeNumberKey}
              onChange={(event) =>
                onThresholdMemoryChange(
                  sanitizeNonNegativeNumber(event.target.value),
                )
              }
            />
          </label>
          <label className={lockedClass} {...lockAttrs}>
            <span>设备电池温度告警阈值（℃）</span>
            <input
              id="threshold-temp"
              type="number"
              step="0.1"
              min="0"
              placeholder="例如 42"
              value={thresholdTemp}
              onKeyDown={guardNonNegativeNumberKey}
              onChange={(event) =>
                onThresholdTempChange(
                  sanitizeNonNegativeNumber(event.target.value),
                )
              }
            />
          </label>
        </div>
      </details>
      {error ? (
        <div className="inline-error creation-error" role="alert">
          {error}
        </div>
      ) : null}
      <div className="setup-actions">
        <span className="muted">
          {!selectedDeviceUdid
            ? "连接 iPhone 后刷新设备"
            : !selectedMetrics.length
              ? "至少选择一项采集指标"
              : startBlockedReason || "采集数据与报告保存在本机"}
        </span>
        <button
          id="session-action-btn"
          type="submit"
          className="primary-btn"
          disabled={
            locked ||
            !selectedDeviceUdid ||
            !selectedMetrics.length ||
            Boolean(startBlockedReason)
          }
        >
          <span className="record-dot" aria-hidden="true" />
          {buttonText}
        </button>
      </div>
    </form>
  );
}
