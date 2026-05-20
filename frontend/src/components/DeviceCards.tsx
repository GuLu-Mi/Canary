import type { CollectorNodeHeartbeat, DeviceInfo } from "../api/types";

export function DeviceCards({ devices }: { devices: DeviceInfo[] }) {
  if (!devices.length) {
    return (
      <div className="empty" id="device-cards">
        暂无可用设备
      </div>
    );
  }

  return (
    <div id="device-cards" className="device-cards">
      {devices.map((device) => (
        <article className="device-card" key={device.udid}>
          <div className="title">{device.name || device.udid || "未命名设备"}</div>
          <div className="meta">
            {device.product_type || "-"} · iOS {device.product_version || "-"} · {device.connection_type || "-"}
          </div>
          <div className="meta">{device.udid}</div>
        </article>
      ))}
    </div>
  );
}

export function NodeCards({ nodes }: { nodes: CollectorNodeHeartbeat[] }) {
  if (!nodes.length) {
    return (
      <div id="node-list" className="device-cards">
        <div className="empty">还没有采集节点上报心跳</div>
      </div>
    );
  }

  return (
    <div id="node-list" className="device-cards">
      {nodes.map((node) => (
        <article className="device-card" key={node.node_id}>
          <div className="title">{node.node_name || node.node_id || "未命名节点"}</div>
          <div className="meta">
            {node.host_name || "-"} · {node.adapter_mode || "-"} · {node.role || "-"}
          </div>
          <div className="meta">
            设备数 {node.device_count || 0} · 活跃会话 {node.running_session_count || 0} · 最近心跳{" "}
            {node.last_seen_at || "-"}
          </div>
        </article>
      ))}
    </div>
  );
}
