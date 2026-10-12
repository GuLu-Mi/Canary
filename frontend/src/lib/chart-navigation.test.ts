import { describe, expect, it } from "vitest";
import { panViewRange, zoomViewRange } from "./chart-navigation";

describe("chart time windows", () => {
  it("pans without changing the visible duration and clamps both endpoints", () => {
    expect(panViewRange({ start: 20, end: 40 }, 10)).toEqual({ start: 30, end: 50 });
    expect(panViewRange({ start: 20, end: 40 }, -100)).toEqual({ start: 0, end: 20 });
    expect(panViewRange({ start: 20, end: 40 }, 100)).toEqual({ start: 80, end: 100 });
    expect(panViewRange({ start: 0, end: 100 }, 30)).toEqual({ start: 0, end: 100 });
  });
  it("zooms around the pointer and stops at the one-second or full window", () => {
    expect(zoomViewRange({ start: 20, end: 40 }, .5, 1, .25)).toEqual({ start: 22.5, end: 32.5 });
    expect(zoomViewRange({ start: 20, end: 21 }, .5, 1)).toEqual({ start: 20, end: 21 });
    expect(zoomViewRange({ start: 20, end: 40 }, 10, 1)).toEqual({ start: 0, end: 100 });
  });
});
