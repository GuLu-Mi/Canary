import type { DashboardState } from "../api/types";

export function HeroHeader({
  state,
  onStartTunnel,
}: {
  state: DashboardState;
  onStartTunnel: () => void;
}) {
  return (
    <header className="hero">
      <div>
        <p className="eyebrow">Canary</p>
        <h1>{state.app_name}</h1>
        <p className="subtitle">
          基于 <code>pymobiledevice3</code> 的 iOS 实时性能监控平台，提供设备管理、实时采集、日志、告警、报告与会话对比。
        </p>
      </div>
      <div className="hero-meta">
        <div className="meta-card">
          <span>Role</span>
          <strong>{state.role}</strong>
          <div className="meta-sub">{state.node_name}</div>
        </div>
        <div className="meta-card">
          <span>Adapter</span>
          <strong id="adapter-mode">{state.adapter_mode}</strong>
        </div>
        {state.collection_enabled && (
          <div className="meta-card">
            <span>Tunneld</span>
            <strong id="tunneld-state">{state.tunneld_running ? "running" : "stopped"}</strong>
          </div>
        )}
        {state.collection_enabled && (
          <button id="start-tunnel-btn" className="secondary-btn" type="button" onClick={onStartTunnel}>
            启动 Tunneld
          </button>
        )}
      </div>
    </header>
  );
}
