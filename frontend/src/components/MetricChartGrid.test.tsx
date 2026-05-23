import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { MetricChartGrid } from "./MetricChartGrid";

describe("MetricChartGrid", () => {
  it("uses failed metric state for the empty chart text", () => {
    render(
      <MetricChartGrid
        detail={{
          ...sessionDetailFixture,
          session: { ...sessionDetailFixture.session, metrics: ["cpu"] },
          metrics: { ...sessionDetailFixture.metrics, cpu_usage: [] },
          metric_states: {
            cpu_usage: {
              state: "failed",
              stream_name: "sysmon",
              first_sample_ts: null,
              last_sample_ts: null,
              last_event_ts: "2026-05-19 12:00:10",
              message: "retry limit exceeded",
            },
          },
          metric_gaps: {},
          logs: [],
        }}
      />,
    );

    expect(screen.getByText("采样失败，请查看日志")).toBeInTheDocument();
    expect(screen.queryByText("等待数据")).not.toBeInTheDocument();
  });
});
