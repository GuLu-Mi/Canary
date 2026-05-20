import type { DeviceInfo } from "../api/types";
import { SearchSelect } from "./SearchSelect";

function deviceOptionMeta(device: DeviceInfo): string {
  return [device.product_type || "-", device.product_version ? `iOS ${device.product_version}` : "-", device.connection_type || "-"].join(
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
        value: device.udid,
        title: device.name || device.udid || "未命名设备",
        meta: deviceOptionMeta(device),
        triggerLabel: device.name || device.udid || "未命名设备",
      }))}
      statusText={devices.length ? undefined : "当前没有连接设备"}
    />
  );
}
