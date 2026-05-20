import type { SessionDetail } from "../api/types";
import { buildRenderChartData, type ChartSpec } from "../lib/chart";

export function MetricChart({ detail, spec, emptyText }: { detail: SessionDetail; spec: ChartSpec; emptyText: string }) {
  const chart = buildRenderChartData(detail, spec, emptyText);

  if (!chart.hasData) {
    return (
      <div className="chart-card">
        <div className="title">{chart.title}</div>
        <div className="empty">{chart.emptyText}</div>
      </div>
    );
  }

  const plotWidth = chart.width - chart.padding.left - chart.padding.right;
  const plotHeight = chart.height - chart.padding.top - chart.padding.bottom;

  return (
    <div className="chart-card">
      <div className="chart-card-head">
        <div className="title">{chart.title}</div>
        <div className="chart-meta">{chart.summaryText}</div>
      </div>
      <svg viewBox={`0 0 ${chart.width} ${chart.height}`} preserveAspectRatio="none">
        <rect x="0" y="0" width={chart.width} height={chart.height} rx="18" fill="#f7fbff" />
        {chart.horizontalGrid.map((line) => (
          <g key={`h-${line.y}-${line.label}`}>
            <line
              x1={chart.padding.left}
              y1={line.y}
              x2={chart.width - chart.padding.right}
              y2={line.y}
              stroke="#dbe7f2"
              strokeDasharray="4 4"
            />
            <text x={chart.padding.left - 10} y={line.y + 4} textAnchor="end" fontSize="12" fill="#60758b">
              {line.label}
            </text>
          </g>
        ))}
        {chart.verticalGrid.map((line) => (
          <g key={`v-${line.x}-${line.label}`}>
            <line x1={line.x} y1={chart.padding.top} x2={line.x} y2={chart.height - chart.padding.bottom} stroke="#eef4f9" />
            <text x={line.x} y={chart.height - 16} textAnchor="middle" fontSize="12" fill="#60758b">
              {line.label}
            </text>
          </g>
        ))}
        <line
          x1={chart.padding.left}
          y1={chart.height - chart.padding.bottom}
          x2={chart.width - chart.padding.right}
          y2={chart.height - chart.padding.bottom}
          stroke="#a8bfd6"
        />
        <line
          x1={chart.padding.left}
          y1={chart.padding.top}
          x2={chart.padding.left}
          y2={chart.height - chart.padding.bottom}
          stroke="#a8bfd6"
        />
        {chart.polyline ? <polyline fill="none" stroke="#0b6fbf" strokeWidth="3" points={chart.polyline} /> : null}
        {chart.lastPoint ? <circle cx={chart.lastPoint.x} cy={chart.lastPoint.y} r="4" fill="#0b6fbf" /> : null}
        <text x={chart.padding.left + plotWidth / 2} y={chart.height - 2} textAnchor="middle" fontSize="12" fill="#60758b">
          运行时间
        </text>
        <text
          x="20"
          y={chart.padding.top + plotHeight / 2}
          textAnchor="middle"
          fontSize="12"
          fill="#60758b"
          transform={`rotate(-90 20 ${chart.padding.top + plotHeight / 2})`}
        >
          {chart.unit ? `数值 (${chart.unit})` : "数值"}
        </text>
      </svg>
    </div>
  );
}
