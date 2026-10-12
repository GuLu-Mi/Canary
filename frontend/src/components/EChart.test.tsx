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
    containPixel: () => true,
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
  state.start = 0;
  state.end = 100;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(125);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("EChart interactions", () => {
  it("keeps a primary touch drag when a second pointer moves or loses capture", () => {
    const view = render(<EChart option={{}} viewRange={{ start: 20, end: 40 }} />);
    const container = view.container.firstElementChild as HTMLElement;
    const captured = new Set<number>();
    container.setPointerCapture = id => { captured.add(id); };
    container.hasPointerCapture = id => captured.has(id);
    container.releasePointerCapture = id => { captured.delete(id); };
    const pointer = (type: string, id: number, x: number, isPrimary = true) => {
      const event = new MouseEvent(type, { clientX: x, clientY: 40, button: 0, bubbles: true, cancelable: true });
      Object.defineProperties(event, { pointerId: { value: id }, pointerType: { value: "touch" }, isPrimary: { value: isPrimary } });
      container.dispatchEvent(event);
    };
    pointer("pointerdown", 1, 200);
    pointer("pointermove", 1, 160);
    expect(state.start).toBe(21);
    pointer("pointerdown", 2, 700, false);
    pointer("pointermove", 2, 660, false);
    expect(state.start).toBe(21);
    pointer("lostpointercapture", 2, 660, false);
    pointer("pointermove", 1, 120);
    expect(state.start).toBe(22);
    expect(state.end).toBe(42);
    pointer("pointercancel", 1, 120);
    expect(container).not.toHaveClass("is-panning");
  });
  it.each([
    { deltaX: 80, deltaY: 8, shiftKey: false },
    { deltaX: 0, deltaY: 80, shiftKey: true },
  ])("pans a zoomed chart with horizontal or Shift wheel while retaining its span: %j", (input) => {
    const view = render(<EChart option={{}} viewRange={{ start: 20, end: 40 }} />);
    const container = view.container.firstElementChild!;
    const wheel = new WheelEvent("wheel", { ...input, bubbles: true, cancelable: true });
    container.dispatchEvent(wheel);
    expect(wheel.defaultPrevented).toBe(true);
    expect(state.start).toBe(22);
    expect(state.end).toBe(42);
  });
  it.each([{ deltaX: 30, deltaY: 80 }, { deltaX: 3, deltaY: 1 }])("preserves page scrolling for vertical and small diagonal input: %j", (input) => {
    const view = render(<EChart option={{}} viewRange={{ start: 20, end: 40 }} />);
    const wheel = new WheelEvent("wheel", { ...input, bubbles: true, cancelable: true });
    view.container.firstElementChild!.dispatchEvent(wheel);
    expect(wheel.defaultPrevented).toBe(false);
    expect(state.start).toBe(20);
    expect(state.end).toBe(40);
  });
  it.each(["ctrlKey", "metaKey"])("preserves browser wheel shortcuts with %s", (modifier) => {
    const view = render(<EChart option={{}} viewRange={{ start: 20, end: 40 }} />);
    const wheel = new WheelEvent("wheel", { deltaX: 80, deltaY: -100, altKey: true, [modifier]: true, bubbles: true, cancelable: true });
    view.container.firstElementChild!.dispatchEvent(wheel);
    expect(wheel.defaultPrevented).toBe(false);
    expect(state.start).toBe(20);
    expect(state.end).toBe(40);
  });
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
