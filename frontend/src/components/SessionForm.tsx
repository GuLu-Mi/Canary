import type { ReactNode } from "react";
import type { AppInfo, DeviceInfo } from "../api/types";
import {
  guardNonNegativeNumberKey,
  sanitizeNonNegativeNumber,
} from "../lib/validation";
import { BundlePicker } from "./BundlePicker";
import { DevicePicker } from "./DevicePicker";
import { memoryThresholdLabel, metricOptionsForPlatform, type MetricOptionValue } from "../lib/metrics";
export { METRIC_OPTIONS, type MetricOptionValue } from "../lib/metrics";
export type SessionActionMode = "start" | "stop" | "stopping";

export function SessionForm({
  devices,
  devicesLoading = false,
  apps,
  selectedDeviceUdid,
  selectedBundleId,
  sessionName,
  durationSec,
  thresholdCpu,
  thresholdMemory,
  selectedMetrics,
  bundleSearch,
  appsLoading,
  appNamesLoading = false,
  appsError,
  detectingApp,
  detectBlockedReason,
  detectionMessage,
  detectionFailed,
  onDetectApp,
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
  onMetricToggle,
  onAction,
}: {
  devices: DeviceInfo[];
  devicesLoading?: boolean;
  apps: AppInfo[];
  selectedDeviceUdid: string;
  selectedBundleId: string;
  sessionName: string;
  durationSec: string;
  thresholdCpu: string;
  thresholdMemory: string;
  selectedMetrics: MetricOptionValue[];
  bundleSearch: string;
  appsLoading: boolean;
  appNamesLoading?: boolean;
  appsError: boolean;
  detectingApp: boolean;
  detectBlockedReason?: string;
  detectionMessage?: string | null;
  detectionFailed: boolean;
  onDetectApp: () => void;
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
  onMetricToggle: (value: MetricOptionValue, checked: boolean) => void;
  onAction: () => void;
}) {
  const platform = devices.find(device => device.device_id === selectedDeviceUdid)?.platform;
  const metricOptions = metricOptionsForPlatform(platform);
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
            loading={devicesLoading}
            value={selectedDeviceUdid}
            locked={locked}
            onChange={onDeviceChange}
          />
        </div>
        <div className="field">
          <div className="app-field-heading">
            <span>应用</span>
            <button
              type="button"
              className="quiet-btn detect-app-btn"
              disabled={locked || detectingApp || Boolean(detectBlockedReason)}
              aria-busy={detectingApp}
              title={detectBlockedReason || "检测所选手机当前打开的应用"}
              onClick={onDetectApp}
            >
              {detectingApp ? "检测中…" : "检测当前应用"}
            </button>
          </div>
          <BundlePicker
            apps={apps}
            value={selectedBundleId}
            deviceSelected={Boolean(selectedDeviceUdid)}
            locked={locked}
            loading={appsLoading}
            namesLoading={appNamesLoading}
            error={appsError}
            search={bundleSearch}
            onSearchChange={onBundleSearchChange}
            onChange={onBundleChange}
          />
          {selectedBundleId ? <span className="app-identifier">{selectedBundleId}</span> : null}
          {detectionMessage ? (
            <span className={detectionFailed ? "app-detection-message detection-error" : "app-detection-message"} role={detectionFailed ? "alert" : "status"}>
              {detectionMessage}
            </span>
          ) : detectBlockedReason && selectedDeviceUdid ? (
            <span className="app-detection-message">{detectBlockedReason}</span>
          ) : null}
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
          {metricOptions.map((metric) => (
            <label key={metric.value} className={lockedClass} {...lockAttrs}>
              <input
                type="checkbox"
                value={metric.value}
                disabled={locked}
                checked={selectedMetrics.includes(metric.value)}
                onChange={event => onMetricToggle(metric.value, event.target.checked)}
              />
              {metric.label}
            </label>
          ))}
        </div>
      </fieldset>
      <details className="setup-advanced">
        <summary>告警设置</summary>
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
            <span>{memoryThresholdLabel(platform)}</span>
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
            ? devicesLoading ? "正在查找设备，可先填写采集配置" : "连接设备后刷新"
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
            detectingApp ||
            !selectedDeviceUdid ||
            !selectedBundleId ||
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
