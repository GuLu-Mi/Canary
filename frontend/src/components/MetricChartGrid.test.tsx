import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { androidDefinitions, androidScreenDefinition, iosDefinitions } from "../test/presentation-fixtures";
import { ThemeProvider } from "../theme";
import { MetricChartGrid } from "./MetricChartGrid";

afterEach(cleanup);

describe("MetricChartGrid", () => {
  it.each([
    ["unsupported", "这台设备暂时无法读取应用帧率"],
    ["failed", "读取应用性能数据失败，请检查设备连接"],
    ["waiting_target", "等待应用启动后继续采集"],
    ["gap", "设备连接已断开，正在等待恢复"],
  ] as const)("shows the collection reason in an empty %s chart", (state, message) => {
    const { container } = render(
      <ThemeProvider>
        <MetricChartGrid detail={{
          ...sessionDetailFixture,
          live: true,
          metrics: { ...sessionDetailFixture.metrics, cpu_usage: [] },
          metric_states: {
            cpu_usage: {
              state, message, stream_name: "sysmon",
              first_sample_ts: null, last_sample_ts: null, last_event_ts: null,
            },
          },
        }} />
      </ThemeProvider>,
    );
    const empty = container.querySelector('[data-metric="cpu_usage"] .track-empty');
    expect(empty).toHaveTextContent(message);
    expect(empty).not.toHaveTextContent("等待数据");
  });
  it("shows every selected chart in capture order, with memory charts together", () => {
    const { container } = render(
      <ThemeProvider>
        <MetricChartGrid detail={sessionDetailFixture} />
      </ThemeProvider>,
    );
    expect(
      [...container.querySelectorAll(".metric-track")].map((track) =>
        track.getAttribute("data-metric"),
      ),
    ).toEqual([
      "cpu_usage",
      "phys_footprint_mb",
      "resident_size_mb",
      "app_fps",
      "app_network_kbps",
      "app_energy_impact",
    ]);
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
                message: null,
              },
            },
            metric_gaps: {},
            logs: [],
          }}
        />
      </ThemeProvider>,
    );

    expect(document.querySelector('[data-metric="cpu_usage"] .track-empty')).toHaveTextContent("采样失败，请查看日志");
    expect(screen.queryByText("等待数据")).not.toBeInTheDocument();
  });
});

it.each([
  [androidDefinitions, "android_screen_fps", "设备屏幕", "屏幕帧率", "PSS · 主进程", false],
  [androidDefinitions, "android_screen_fps", "设备屏幕", "屏幕帧率", "PSS · 主进程", true],
  [iosDefinitions, "app_fps", "设备屏幕", "屏幕帧率", "Footprint · 主进程", false],
  [iosDefinitions, "app_fps", "设备屏幕", "屏幕帧率", "Footprint · 主进程", true],
] as const)("keeps frame scope and memory meaning visible for current definitions", (definitions, fpsId, scope, focusLabel, memoryMeaning, live) => {
  const { container } = render(<ThemeProvider><MetricChartGrid detail={{ ...sessionDetailFixture, live, definitions: [...definitions], metrics: {} }} /></ThemeProvider>);
  const fps = container.querySelector(`[data-metric="${fpsId}"]`)!;
  expect(fps.querySelector(".track-label")).toHaveTextContent(focusLabel);
  expect(fps).toHaveTextContent(scope);
  expect(screen.getByRole("option", { name: focusLabel })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: `聚焦${focusLabel}` })).toBeInTheDocument();
  expect(container).toHaveTextContent(memoryMeaning);
  expect(container).toHaveTextContent("RSS · 主进程");
  expect(container).not.toHaveTextContent(/android\.surface|instruments\.graphics|android\.meminfo/);
});

it('uses the same memory palette for both platforms from saved metric groups', () => {
  const { container } = render(<ThemeProvider><MetricChartGrid detail={{...sessionDetailFixture, definitions:[...androidDefinitions, ...iosDefinitions], metrics:{}}}/></ThemeProvider>);
  const color = (id:string) => (container.querySelector(`[data-metric="${id}"] .track-label i`) as HTMLElement).style.background;
  expect(color('android_pss_mib')).toBe(color('phys_footprint_mb'));
  expect(color('android_rss_mib')).toBe(color('resident_size_mb'));
});

it.each([
  ["switching", null, "画面切换中"],
  ["switching", "正在切换到小窗画面", "正在切换到小窗画面"],
  ["waiting_target", null, "当前画面暂未提供帧率"],
] as const)("describes %s without calling normal frame changes an interruption", (state, message, text) => {
  const { container } = render(<ThemeProvider><MetricChartGrid detail={{
    ...sessionDetailFixture, live: true, definitions: [androidScreenDefinition], metrics: {},
    metric_states: { android_screen_fps: { state, message, stream_name: "android_screen_fps", first_sample_ts: null, last_sample_ts: null, last_event_ts: "2026-05-19 12:00:20" } },
  }} /></ThemeProvider>);
  const track = container.querySelector('[data-metric="android_screen_fps"]')!;
  expect(track.querySelector('.track-empty')).toHaveTextContent(text);
  expect(track).toHaveTextContent(text);
  expect(track).not.toHaveTextContent(/采样中断|采集中断|设备连接已断开/);
});

it("clears stale switching text when collection resumes even with an existing reading", () => {
  const detail = {
    ...sessionDetailFixture, live: true, definitions: [iosDefinitions[0]],
    metric_states: { app_fps: { state: "switching" as const, message: "正在切换到小窗画面", stream_name: "app_fps", first_sample_ts: null, last_sample_ts: "2026-05-19 12:01:00", last_event_ts: "2026-05-19 12:01:01" } },
  };
  const { container, rerender } = render(<ThemeProvider><MetricChartGrid detail={detail} /></ThemeProvider>);
  expect(container.querySelector('[role="status"]')).toHaveTextContent("正在切换到小窗画面");
  rerender(<ThemeProvider><MetricChartGrid detail={{ ...detail, metric_states: { app_fps: { ...detail.metric_states.app_fps, state: "collecting" } } }} /></ThemeProvider>);
  expect(container.querySelector('[role="status"]')).toBeNull();
  expect(container).not.toHaveTextContent("正在切换到小窗画面");
  expect(container.querySelector('.track-value')).toHaveTextContent('60.0');
});
