import type { CompareResult, SessionDetail } from "../api/types";
import { reportUrl } from "../lib/report-url";
import { AlertsPanel } from "./AlertsPanel";
import { CompareDetail } from "./ComparePanel";
import { LogsPanel } from "./LogsPanel";
import { MetricChartGrid } from "./MetricChartGrid";
import { SummaryGrid } from "./SummaryGrid";

export type DetailMode = "home" | "session" | "compare";

export function DetailPanel({
  detail,
  compareDetail,
  compareEmptyMessage,
  detailMode,
  defaultNodeName,
  collectionLocked,
  onBackHome,
}: {
  detail: SessionDetail | null;
  compareDetail: CompareResult | null;
  compareEmptyMessage?: string;
  detailMode: DetailMode;
  defaultNodeName: string;
  collectionLocked: boolean;
  onBackHome: () => void;
}) {
  const isCompare = detailMode === "compare";
  const hasSessionDetail = detailMode === "session" && Boolean(detail?.session);
  const hasActiveDetail = detailMode !== "home";
  const hideSessionActions = hasSessionDetail && collectionLocked;

  return (
    <section className="panel detail-panel">
      <div className="panel-head">
        <h2 id="detail-title">{isCompare ? "会话对比" : "实时详情"}</h2>
        <div className="session-actions">
          {hasActiveDetail && !hideSessionActions ? (
            <button id="back-home-btn" type="button" className="secondary-btn" onClick={onBackHome}>
              回到首页
            </button>
          ) : null}
          {hasSessionDetail && !hideSessionActions && detail ? (
            <a id="report-link" className="secondary-link" href={reportUrl(detail.session.id)} target="_blank" rel="noreferrer">
              打开报告
            </a>
          ) : null}
        </div>
      </div>

      <div id="session-detail-view" hidden={isCompare}>
        <SummaryGrid detail={detailMode === "session" ? detail : null} defaultNodeName={defaultNodeName} />

        <div className="subpanel chart-panel">
          <div className="subpanel-head">
            <div className="title-with-hint">
              <h3>指标曲线</h3>
              {detailMode === "home" ? <span id="chart-hint" className="title-hint">点击左侧采集报告后，这里会显示指标曲线</span> : null}
            </div>
          </div>
          <MetricChartGrid detail={detailMode === "session" ? detail : null} />
        </div>

        <div className="subpanel">
          <div className="subpanel-head">
            <div className="title-with-hint">
              <h3>告警</h3>
              {detailMode === "home" ? <span id="alerts-hint" className="title-hint">点击左侧采集报告后，这里会显示告警信息</span> : null}
            </div>
          </div>
          <AlertsPanel detail={detailMode === "session" ? detail : null} />
        </div>

        <div className="subpanel">
          <div className="subpanel-head">
            <div className="title-with-hint">
              <h3>日志</h3>
              {detailMode === "home" ? <span id="logs-hint" className="title-hint">点击左侧采集报告后，这里会显示日志信息</span> : null}
            </div>
          </div>
          <LogsPanel detail={detailMode === "session" ? detail : null} />
        </div>
      </div>

      <div id="compare-detail-view" hidden={!isCompare}>
        <div className="subpanel compare-detail-panel">
          <div className="subpanel-head">
            <h3>对比详情</h3>
          </div>
          <CompareDetail result={compareDetail} emptyMessage={compareEmptyMessage} />
        </div>
      </div>
    </section>
  );
}
