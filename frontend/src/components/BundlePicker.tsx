import type { AppInfo } from "../api/types";
import { SearchSelect, type SearchSelectOption } from "./SearchSelect";

function normalizeSearchTerm(value: string): string {
  return value.trim().toLowerCase();
}

function bundleOption(app: AppInfo, namesLoading: boolean): SearchSelectOption {
  const hasName = Boolean(app.name && app.name !== app.app_id);
  return {
    value: app.app_id,
    title: hasName ? app.name : namesLoading ? "正在读取应用名" : app.app_id,
    meta: hasName || namesLoading ? app.app_id : undefined,
    triggerLabel: hasName ? app.name : app.app_id,
  };
}

export function BundlePicker({
  apps,
  value,
  deviceSelected,
  locked,
  loading,
  namesLoading = false,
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
  namesLoading?: boolean;
  error: boolean;
  search: string;
  onSearchChange: (value: string) => void;
  onChange: (value: string) => void;
}) {
  const keyword = normalizeSearchTerm(search);
  const matchedApps = keyword
    ? apps.filter((app) => normalizeSearchTerm(`${app.name || ""} ${app.app_id || ""}`).includes(keyword))
    : apps;
  const selectedApp = apps.find((app) => app.app_id === value) ?? null;
  const options = matchedApps.map(app => bundleOption(app, namesLoading));

  let statusText: string | undefined;
  if (!deviceSelected) {
    statusText = undefined;
  } else if (loading) {
    statusText = "应用列表加载中...";
  } else if (error) {
    statusText = "应用列表加载失败，请稍后重试";
  } else if (!matchedApps.length && apps.length) {
    statusText = "没有找到匹配的应用";
  } else if (!matchedApps.length) {
    statusText = "当前设备没有可选应用";
  }

  return (
    <SearchSelect
      id="bundle"
      value={value}
      placeholder={deviceSelected ? "请选择应用" : "先选择设备"}
      disabled={!deviceSelected}
      locked={locked}
      options={
        selectedApp && keyword && !options.some((option) => option.value === value)
          ? [bundleOption(selectedApp, namesLoading), ...options]
          : options
      }
      searchValue={search}
      searchPlaceholder="输入应用名或包名搜索"
      statusText={statusText}
      onSearchChange={onSearchChange}
      onChange={(nextValue) => {
        onChange(nextValue);
        onSearchChange("");
      }}
    />
  );
}
