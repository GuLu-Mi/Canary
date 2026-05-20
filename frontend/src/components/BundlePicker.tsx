import type { AppInfo } from "../api/types";
import { SearchSelect, type SearchSelectOption } from "./SearchSelect";

function normalizeSearchTerm(value: string): string {
  return value.trim().toLowerCase();
}

function bundleTitle(app: AppInfo): string {
  if (!app.bundle_id) return app.name || "仅采集设备级指标";
  if (!app.name || app.name === app.bundle_id) return app.bundle_id;
  return `${app.name} (${app.bundle_id})`;
}

function bundleTriggerLabel(app?: AppInfo | null): string {
  if (!app?.bundle_id) return "仅采集设备级指标";
  return app.name && app.name !== app.bundle_id ? app.name : app.bundle_id;
}

export function BundlePicker({
  apps,
  value,
  deviceSelected,
  locked,
  loading,
  error,
  search,
  onSearchChange,
  onChange,
}: {
  apps: AppInfo[];
  value: string;
  deviceSelected: boolean;
  locked: boolean;
  loading: boolean;
  error: boolean;
  search: string;
  onSearchChange: (value: string) => void;
  onChange: (value: string) => void;
}) {
  const keyword = normalizeSearchTerm(search);
  const matchedApps = keyword
    ? apps.filter((app) => normalizeSearchTerm(`${app.name || ""} ${app.bundle_id || ""}`).includes(keyword))
    : apps;
  const selectedApp = apps.find((app) => app.bundle_id === value) ?? null;
  const options: SearchSelectOption[] = [];

  if (!keyword) {
    options.push({
      value: "",
      title: "仅采集设备级指标",
      meta: "不绑定单个应用进程",
      triggerLabel: "仅采集设备级指标",
    });
  }

  options.push(
    ...matchedApps.map((app) => ({
      value: app.bundle_id,
      title: app.name || "未命名应用",
      meta: app.bundle_id,
      triggerLabel: bundleTriggerLabel(app),
    })),
  );

  let statusText: string | undefined;
  if (!deviceSelected) {
    statusText = undefined;
  } else if (loading) {
    statusText = "应用列表加载中...";
  } else if (error) {
    statusText = "应用列表加载失败，请稍后重试或仅采集设备级指标";
  } else if (!matchedApps.length && apps.length) {
    statusText = "没有找到匹配的应用";
  } else if (!matchedApps.length) {
    statusText = "当前设备没有可选应用";
  }

  return (
    <SearchSelect
      id="bundle"
      value={value}
      placeholder={deviceSelected ? "仅采集设备级指标" : "先选择设备"}
      disabled={!deviceSelected}
      locked={locked}
      options={
        selectedApp && keyword && !options.some((option) => option.value === value)
          ? [{ value, title: bundleTitle(selectedApp), meta: selectedApp.bundle_id, triggerLabel: bundleTriggerLabel(selectedApp) }, ...options]
          : options
      }
      searchValue={search}
      searchPlaceholder="输入应用名或 Bundle ID 搜索"
      statusText={statusText}
      onSearchChange={onSearchChange}
      onChange={(nextValue) => {
        onChange(nextValue);
        onSearchChange("");
      }}
    />
  );
}
