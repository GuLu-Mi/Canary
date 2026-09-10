import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { ThemeProvider } from "../theme";
import { MetricChartGrid } from "./MetricChartGrid";

afterEach(cleanup);

describe("MetricChartGrid", () => {
  it("explains unavailable temperature instead of waiting forever or rendering zero", () => {
    render(
      <ThemeProvider>
        <MetricChartGrid
          detail={{
            ...sessionDetailFixture,
            live: true,
            metrics: { ...sessionDetailFixture.metrics, battery_temp_c: [] },
            metric_states: {
              battery_temp_c: {
                state: "unavailable",
                stream_name: "battery",
                first_sample_ts: null,
                last_sample_ts: null,
                last_event_ts: "2026-05-19 12:00:10",
                message: "设备未提供温度数据，其他指标仍可正常采集。",
              },
            },
          }}
        />
      </ThemeProvider>,
    );
    fireEvent.change(screen.getByRole("combobox", { name: "图表视图" }), {
      target: { value: "battery_temp_c" },
    });
    expect(
      screen.getByText("设备未提供温度数据，其他指标仍可正常采集。"),
    ).toBeVisible();
    expect(screen.queryByText("等待数据")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "退出聚焦电池温度" }),
    ).toHaveAccessibleDescription(/—.*不可用/);
  });
  it("uses failed metric state for the empty chart text", () => {
    render(
      <ThemeProvider>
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
        />
      </ThemeProvider>,
    );

    expect(screen.getByText("采样失败，请查看日志")).toBeInTheDocument();
    expect(screen.queryByText("等待数据")).not.toBeInTheDocument();
  });
});
