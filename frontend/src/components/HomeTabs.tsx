export type HomeTab = "sessions" | "compare";

export function HomeTabs({
  activeTab,
  locked,
  onChange,
}: {
  activeTab: HomeTab;
  locked: boolean;
  onChange: (tab: HomeTab) => void;
}) {
  const lockAttrs = locked ? { "data-collection-locked": "true", "aria-disabled": true } : {};
  return (
    <div className="home-tabs" role="tablist" aria-label="首页内容切换">
      <button
        id="report-tab-btn"
        type="button"
        className={`home-tab${activeTab === "sessions" ? " is-active" : ""}${locked ? " interaction-locked" : ""}`}
        aria-selected={activeTab === "sessions"}
        data-home-tab="sessions"
        onClick={() => onChange("sessions")}
        {...lockAttrs}
      >
        采集报告
      </button>
      <button
        id="compare-tab-btn"
        type="button"
        className={`home-tab${activeTab === "compare" ? " is-active" : ""}${locked ? " interaction-locked" : ""}`}
        aria-selected={activeTab === "compare"}
        data-home-tab="compare"
        onClick={() => onChange("compare")}
        {...lockAttrs}
      >
        会话对比
      </button>
    </div>
  );
}
