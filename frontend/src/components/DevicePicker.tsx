import type { DeviceInfo } from "../api/types";
import { SearchSelect } from "./SearchSelect";

function deviceOptionMeta(device: DeviceInfo): string {
  return [device.model || "-", device.os_version ? `${device.platform === "android" ? "Android" : "iOS"} ${device.os_version}` : "-", device.connection_type || "-"].join(
    " · ",
  );
}

export function DevicePicker({
  devices,
  value,
  locked,
  onChange,
}: {
  devices: DeviceInfo[];
  value: string;
  locked: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <SearchSelect
      id="device"
      value={value}
      placeholder="先选择设备"
      disabled={!devices.length}
      locked={locked}
      onChange={onChange}
      options={devices.map((device) => ({
        value: device.device_id,
        title: device.name || device.device_id || "未命名设备",
        meta: deviceOptionMeta(device),
        triggerLabel: `${device.name || device.device_id} · ${device.platform === "android" ? "Android" : "iOS"} ${device.os_version || ""}`,
      }))}
      statusText={devices.length ? undefined : "当前没有连接设备"}
    />
  );
}
