import { cleanup, render } from "@testing-library/react";
import type { EChartsOption } from "echarts";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { pickLabelStep } from "../lib/chart";
import { EChart } from "./EChart";

const state = vi.hoisted(() => ({ start: 0, end: 100, interval: 300 }));
vi.mock("echarts", () => ({
  connect: vi.fn(),
  init: () => ({
    getWidth: () => 800,
    on: vi.fn(),
    off: vi.fn(),
    dispose: vi.fn(),
    resize: vi.fn(),
    setOption: (option: { xAxis?: { interval?: number } }) => {
      if (option.xAxis?.interval !== undefined)
        state.interval = option.xAxis.interval;
    },
    dispatchAction: (action: { start: number; end: number }) => {
      state.start = action.start;
      state.end = action.end;
    },
    getOption: () => ({
      xAxis: [{ min: 0, max: 1800 }],
      dataZoom: [{ start: state.start, end: state.end }],
    }),
  }),
}));
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(125);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("EChart interactions", () => {
  it("lets ordinary wheel reach native page scrolling even at minimum chart zoom", () => {
    const option: EChartsOption = {
      xAxis: { min: 0, max: 1800 },
      dataZoom: [{ type: "inside" }],
    };
    const view = render(
      <EChart
        option={option}
        minVisibleSec={1}
        viewRange={{ start: 30, end: 30.05 }}
      />,
    );
    const container = view.container.firstElementChild!;
    const renderer = document.createElement("div");
    container.appendChild(renderer);
    const chartWheel = vi.fn((event: Event) => event.preventDefault());
    renderer.addEventListener("wheel", chartWheel);
    const ordinary = new WheelEvent("wheel", {
      deltaY: -100,
      bubbles: true,
      cancelable: true,
    });
    renderer.dispatchEvent(ordinary);
    expect(ordinary.defaultPrevented).toBe(false);
    expect(chartWheel).not.toHaveBeenCalled();
    const modified = new WheelEvent("wheel", {
      deltaY: -100,
      altKey: true,
      bubbles: true,
      cancelable: true,
    });
    renderer.dispatchEvent(modified);
    expect(modified.defaultPrevented).toBe(true);
  });
  it("recomputes ticks when silent reset restores the full duration", () => {
    const option: EChartsOption = {
      xAxis: { min: 0, max: 1800, interval: 300 },
      dataZoom: [{ type: "inside" }],
    };
    const adaptor = (duration: number) => ({
      xAxis: { interval: pickLabelStep(duration) },
    });
    const view = render(
      <EChart
        option={option}
        onVisibleRangeChange={adaptor}
        viewRange={{ start: 30, end: 30.1 }}
      />,
    );
    expect(state.interval).toBe(1);
    view.rerender(
      <EChart
        option={option}
        onVisibleRangeChange={adaptor}
        viewRange={{ start: 0, end: 100 }}
      />,
    );
    expect(state.interval).toBe(300);
  });
});
