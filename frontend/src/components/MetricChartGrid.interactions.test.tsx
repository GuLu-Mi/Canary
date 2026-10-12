import type { KeyboardEventHandler } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { sessionDetailFixture } from "../test/fixtures";
import { ThemeProvider } from "../theme";
import { MetricChartGrid } from "./MetricChartGrid";

vi.mock("./EChart", () => ({
  EChart: ({
    viewRange,
    onViewRangeChange,
    onKeyDown,
    ariaLabel,
  }: {
    ariaLabel?: string;
    onKeyDown?: KeyboardEventHandler<HTMLButtonElement>;
    viewRange: { start: number; end: number };
    onViewRangeChange: (range: { start: number; end: number }) => void;
  }) => (
    <button
      className="test-chart"
      aria-label={ariaLabel}
      onKeyDown={onKeyDown}
      data-range={`${viewRange.start}-${viewRange.end}`}
      onClick={() => onViewRangeChange({ start: 30, end: 60 })}
    >
      模拟图表缩放
    </button>
  ),
}));
afterEach(cleanup);

describe("track interactions", () => {
  it("pans and zooms only the selected track with its controls", () => {
    const { container } = render(<ThemeProvider><MetricChartGrid detail={sessionDetailFixture} /></ThemeProvider>);
    const chart = (name: string) => container.querySelector(`[data-metric="${name}"] .test-chart`)!;
    fireEvent.click(chart("cpu_usage"));
    fireEvent.click(screen.getByRole("button", { name: "CPU 使用率向后平移" }));
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "48-78");
    expect(chart("phys_footprint_mb")).toHaveAttribute("data-range", "0-100");
    fireEvent.click(screen.getByRole("button", { name: "CPU 使用率放大" }));
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "55.5-70.5");
    fireEvent.click(screen.getByRole("button", { name: "还原CPU 使用率缩放" }));
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "0-100");
  });
  it("keeps reading keys and adds modified panning without consuming browser shortcuts", () => {
    const { container } = render(<ThemeProvider><MetricChartGrid detail={sessionDetailFixture} /></ThemeProvider>);
    const cpu = container.querySelector('[data-metric="cpu_usage"] .test-chart')!;
    fireEvent.click(cpu);
    fireEvent.keyDown(cpu, { key: "ArrowRight", shiftKey: true });
    expect(cpu).toHaveAttribute("data-range", "33-63");
    const browserZoom = new KeyboardEvent("keydown", { key: "=", ctrlKey: true, bubbles: true, cancelable: true });
    cpu.dispatchEvent(browserZoom);
    expect(browserZoom.defaultPrevented).toBe(false);
    expect(cpu).toHaveAttribute("data-range", "33-63");
  });
  it("keeps each metric zoom across focus, overview, and individual reset", () => {
    const { container } = render(
      <ThemeProvider>
        <MetricChartGrid detail={sessionDetailFixture} />
      </ThemeProvider>,
    );
    const chart = (name: string) =>
      container.querySelector(`[data-metric="${name}"] .test-chart`)!;
    fireEvent.click(chart("cpu_usage"));
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "30-60");
    expect(chart("phys_footprint_mb")).toHaveAttribute("data-range", "0-100");
    fireEvent.click(chart("phys_footprint_mb"));
    fireEvent.click(screen.getByRole("button", { name: "聚焦CPU 使用率（主进程）" }));
    expect(container.querySelectorAll(".test-chart")).toHaveLength(1);
    fireEvent.change(screen.getByRole("combobox", { name: "图表视图" }), {
      target: { value: "" },
    });
    expect(container.querySelectorAll(".test-chart")).toHaveLength(6);
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "30-60");
    expect(chart("phys_footprint_mb")).toHaveAttribute("data-range", "30-60");
    expect(chart("resident_size_mb")).toHaveAttribute("data-range", "0-100");
    fireEvent.click(screen.getByRole("button", { name: "还原CPU 使用率缩放" }));
    expect(chart("cpu_usage")).toHaveAttribute("data-range", "0-100");
    expect(chart("phys_footprint_mb")).toHaveAttribute("data-range", "30-60");
  });
  it("switches between the overview and a metric with one view selector", () => {
    const { container } = render(
      <ThemeProvider>
        <MetricChartGrid detail={sessionDetailFixture} />
      </ThemeProvider>,
    );
    const selector = screen.getByRole("combobox", { name: "图表视图" });
    expect(selector).toHaveValue("");
    fireEvent.change(selector, { target: { value: "resident_size_mb" } });
    expect(container.querySelectorAll(".metric-track")).toHaveLength(1);
    expect(container.querySelector(".metric-track")).toHaveAttribute(
      "data-metric",
      "resident_size_mb",
    );
    fireEvent.change(selector, { target: { value: "" } });
    expect(container.querySelectorAll(".metric-track")).toHaveLength(6);
  });
  it("inspects one chart with the keyboard without moving another chart reading", () => {
    render(
      <ThemeProvider>
        <MetricChartGrid detail={sessionDetailFixture} />
      </ThemeProvider>,
    );
    const cpu = screen.getByRole("button", { name: "聚焦CPU 使用率（主进程）" });
    expect(cpu).toHaveAccessibleDescription(/40.0.*平均 25.00 · 峰值 40.00/);
    const memory = screen.getByRole("button", { name: "聚焦内存占用（Footprint · 主进程）" });
    const memoryId = memory.getAttribute("aria-describedby")!;
    const originalMemory = document.getElementById(memoryId)?.textContent;
    const cpuChart = screen.getByRole("button", { name: /CPU 使用率（主进程）图表/ });
    fireEvent.keyDown(cpuChart, { key: "Home" });
    expect(cpu).toHaveAccessibleDescription(/10.0.*采样于 0.0秒/);
    expect(document.getElementById(memoryId)?.textContent).toBe(originalMemory);
    fireEvent.keyDown(cpuChart, { key: "Escape" });
    expect(cpu).toHaveAccessibleDescription(/40.0/);
    expect(
      screen.queryByRole("slider", { name: "时间位置" }),
    ).not.toBeInTheDocument();
  });
});
