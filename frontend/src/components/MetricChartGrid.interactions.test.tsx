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
  it("keeps each metric zoom across focus, expansion, and individual reset", () => {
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
    fireEvent.click(screen.getByRole("button", { name: "聚焦CPU 使用率" }));
    expect(container.querySelectorAll(".test-chart")).toHaveLength(1);
    fireEvent.change(screen.getByRole("combobox", { name: "图表视图" }), {
      target: { value: "" },
    });
    fireEvent.click(screen.getByRole("button", { name: "扩展指标 · 3 +" }));
    expect(container.querySelectorAll(".test-chart")).toHaveLength(7);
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
    expect(container.querySelectorAll(".metric-track")).toHaveLength(4);
  });
  it("inspects one chart with the keyboard without moving another chart reading", () => {
    render(
      <ThemeProvider>
        <MetricChartGrid detail={sessionDetailFixture} />
      </ThemeProvider>,
    );
    const cpu = screen.getByRole("button", { name: "聚焦CPU 使用率" });
    expect(cpu).toHaveAccessibleDescription(/40.0.*平均 25.00 · 峰值 40.00/);
    const memory = screen.getByRole("button", { name: "聚焦物理内存" });
    const memoryId = memory.getAttribute("aria-describedby")!;
    const originalMemory = document.getElementById(memoryId)?.textContent;
    const cpuChart = screen.getByRole("button", { name: /CPU 使用率图表/ });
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
