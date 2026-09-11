import type { DashboardState } from "../api/types";

export function HeroHeader({
  state,
  onStartTunnel,
  busy = false,
}: {
  state: DashboardState;
  onStartTunnel: () => void;
  busy?: boolean;
}) {
  return (
    <details className="connection-status">
      <summary>
        <span className="dot" />
        {state.adapter_mode === "-" ? "连接本地服务…" : "本地连接"}
      </summary>
      <div className="connection-panel">
        <p>
          采集方式 <strong id="adapter-mode">{state.adapter_mode}</strong>
        </p>
        <p>
          iOS 设备隧道{" "}
          <strong id="tunneld-state">
            {state.tunneld_running ? "已启动" : "未启动"}
          </strong>
        </p>
        <button
          id="start-tunnel-btn"
          className="secondary-btn"
          type="button"
          disabled={busy || state.tunneld_running}
          onClick={onStartTunnel}
        >
          {busy ? "正在启动…" : "启动 iOS 设备隧道"}
        </button>
      </div>
    </details>
  );
}
