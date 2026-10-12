import { expect, test, type Locator, type WebSocketRoute } from "@playwright/test";
import { sessionDetailFixture } from "../src/test/fixtures";
import { formatDuration } from "../src/lib/format";

function longSession() {
  const detail = structuredClone(sessionDetailFixture);
  detail.session.ended_at = "2026-05-19 17:45:00";
  detail.session.duration_sec = 20700;
  detail.session.session_name = "横滑与页面滚动检查";
  for (const [name, points] of Object.entries(detail.metrics)) {
    const sample = points[0];
    detail.metrics[name] = Array.from({ length: 346 }, (_, index) => ({
      ...sample,
      elapsed_sec: index * 60,
      value: (sample.value ?? 0) + index % 20,
    }));
  }
  return detail;
}

async function windowOf(chart: Locator) {
  return chart.evaluate(el => ({
    start: Number((el as HTMLElement).dataset.rangeStart),
    end: Number((el as HTMLElement).dataset.rangeEnd),
  }));
}

test("horizontal, Shift wheel, dragging and slider panning preserve independent windows and vertical page scrolling", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 850 });
  await page.route("**/api/sessions/session-1", route => route.fulfill({ json: longSession() }));
  await page.routeWebSocket("**/ws/sessions/session-1", socket => socket.close());
  await page.goto("/?session=session-1");
  const cpu = page.locator('[data-metric="cpu_usage"] .metric-echart');
  const memory = page.locator('[data-metric="phys_footprint_mb"] .metric-echart');
  const zoom = page.getByRole("button", { name: "CPU 使用率放大", exact: true });
  const reset = page.getByRole("button", { name: "还原CPU 使用率缩放", exact: true });
  await zoom.click();
  await zoom.click();
  const baseline = await windowOf(cpu);
  expect(baseline).toEqual({ start: 37.5, end: 62.5 });
  await cpu.hover();
  const scrollBefore = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(160, 10);
  await expect.poll(async () => (await windowOf(cpu)).start).toBeGreaterThan(baseline.start);
  const horizontal = await windowOf(cpu);
  expect(horizontal.end - horizontal.start).toBeCloseTo(25, 5);
  expect(await page.evaluate(() => window.scrollY)).toBe(scrollBefore);
  expect(await windowOf(memory)).toEqual({ start: 0, end: 100 });

  await page.mouse.wheel(8, 240);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(scrollBefore);
  expect(await windowOf(cpu)).toEqual(horizontal);

  await cpu.hover();
  await page.keyboard.down("Shift");
  await page.mouse.wheel(0, 100);
  await page.keyboard.up("Shift");
  await expect.poll(async () => (await windowOf(cpu)).start).toBeGreaterThan(horizontal.start);
  const shifted = await windowOf(cpu);
  expect(shifted.end - shifted.start).toBeCloseTo(25, 5);
  await cpu.scrollIntoViewIfNeeded();
  const box = (await cpu.boundingBox())!;
  await page.mouse.move(box.x + box.width * .65, box.y + 60);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * .45, box.y + 60, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await windowOf(cpu)).start).toBeGreaterThan(shifted.start);
  expect((await windowOf(cpu)).end - (await windowOf(cpu)).start).toBeCloseTo(25, 5);

  await reset.click();
  await zoom.click();
  await zoom.click();
  await expect.poll(() => windowOf(cpu)).toEqual({ start: 37.5, end: 62.5 });
  await cpu.scrollIntoViewIfNeeded();
  const sliderBox = await cpu.evaluate(el => {
    const chart = el.getBoundingClientRect();
    const tint = getComputedStyle(document.documentElement).getPropertyValue('--cs-tint').trim();
    const selected = [...el.querySelectorAll('svg path')].find(path => {
      const b = path.getBoundingClientRect();
      return path.getAttribute('fill') === tint && b.height > 0 && b.height <= 20 && b.top > chart.bottom - 30;
    });
    if (!selected) throw new Error('The visible timeline window must have a draggable slider body');
    const b = selected.getBoundingClientRect();
    return { x: b.x, y: b.y, width: b.width, height: b.height };
  });
  const x = sliderBox.x + sliderBox.width / 2;
  const y = sliderBox.y + sliderBox.height / 2;
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + sliderBox.width * .4, y, { steps: 6 });
  await page.mouse.up();
  await expect.poll(async () => (await windowOf(cpu)).start).toBeGreaterThan(37.5);
  expect((await windowOf(cpu)).end - (await windowOf(cpu)).start).toBeCloseTo(25, 2);
  expect(await windowOf(memory)).toEqual({ start: 0, end: 100 });
  const selected = await windowOf(cpu);
  await expect(page.locator('[data-metric="cpu_usage"] .track-range')).toHaveText(
    `${formatDuration(20700 * selected.start / 100)} — ${formatDuration(20700 * selected.end / 100)}`,
  );
  await page.screenshot({ path: testInfo.outputPath("chart-panning.png"), fullPage: true });
});

test("panned windows survive data refresh and focus changes without changing chart positions", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 850 });
  const detail = longSession();
  let socket: WebSocketRoute;
  await page.route("**/api/sessions/session-1", route => route.fulfill({ json: detail }));
  await page.routeWebSocket("**/ws/sessions/session-1", route => { socket = route; });
  await page.goto("/?session=session-1");
  const cpu = page.locator('[data-metric="cpu_usage"] .metric-echart');
  await page.getByRole("button", { name: "CPU 使用率放大", exact: true }).click();
  await page.getByRole("button", { name: "CPU 使用率向后平移", exact: true }).click();
  const baseline = await windowOf(cpu);
  const positions = () => page.locator('.metric-echart').evaluateAll(charts => charts.map(el => {
    const b = el.getBoundingClientRect();
    return { top: Math.round(b.top + window.scrollY), height: Math.round(b.height) };
  }));
  const before = await positions();
  detail.metrics.cpu_usage.at(-1)!.value = 999;
  socket!.send(JSON.stringify({ type: "snapshot", detail }));
  await expect(page.locator('[data-metric="cpu_usage"] .track-value')).toContainText("999.0");
  expect(await windowOf(cpu)).toEqual(baseline);
  expect(await positions()).toEqual(before);
  await page.getByRole("button", { name: "聚焦CPU 使用率（主进程）", exact: true }).click();
  await page.getByRole("combobox", { name: "图表视图" }).selectOption("");
  expect(await windowOf(cpu)).toEqual(baseline);
  await page.screenshot({ path: testInfo.outputPath("chart-refreshed.png"), fullPage: true });
});

test("all timeline controls stay visible and fit their toolbar across screen widths", async ({ page }) => {
  await page.route("**/api/sessions/session-1", route => route.fulfill({ json: longSession() }));
  await page.routeWebSocket("**/ws/sessions/session-1", socket => socket.close());
  await page.goto("/?session=session-1");
  await expect(page.locator('.metric-echart svg')).toHaveCount(6);
  for (const width of [1280, 720, 390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await expect.poll(() => page.locator('.track-navigation').evaluateAll(toolbars => toolbars.every(toolbar => {
      const parent = toolbar.getBoundingClientRect();
      return [...toolbar.querySelectorAll('button')].every(button => {
        const bounds = button.getBoundingClientRect();
        return getComputedStyle(button).visibility === 'visible'
          && bounds.left >= parent.left - 1 && bounds.right <= parent.right + 1
          && bounds.top >= parent.top - 1 && bounds.bottom <= parent.bottom + 1;
      });
    })), `Every timeline control must fit at ${width}px`).toBe(true);
  }
});

test("a brief data gap immediately after panning preserves the new window on recovery", async ({ page }) => {
  const detail = longSession();
  let socket: WebSocketRoute;
  await page.route("**/api/sessions/session-1", route => route.fulfill({ json: detail }));
  await page.routeWebSocket("**/ws/sessions/session-1", route => { socket = route; });
  await page.goto("/?session=session-1");
  const cpu = page.locator('[data-metric="cpu_usage"] .metric-echart');
  await page.getByRole("button", { name: "CPU 使用率放大", exact: true }).click();
  await page.getByRole("button", { name: "CPU 使用率放大", exact: true }).click();
  await cpu.hover();
  await page.mouse.wheel(80, 0);
  const panned = await windowOf(cpu);
  expect(panned.start).toBeGreaterThan(37.5);
  socket!.send(JSON.stringify({ type: "snapshot", detail: { ...detail, metrics: { ...detail.metrics, cpu_usage: [] } } }));
  await expect(page.locator('[data-metric="cpu_usage"] .track-empty')).toBeVisible();
  socket!.send(JSON.stringify({ type: "snapshot", detail }));
  await expect(cpu.locator('svg')).toBeVisible();
  const recovered = await windowOf(cpu);
  expect(recovered.start).toBeCloseTo(panned.start, 5);
  expect(recovered.end).toBeCloseTo(panned.end, 5);
});

test("theme switches recolor the timeline slider without resetting its window", async ({ page }, testInfo) => {
  await page.route("**/api/sessions/session-1", route => route.fulfill({ json: longSession() }));
  await page.routeWebSocket("**/ws/sessions/session-1", socket => socket.close());
  await page.goto("/?session=session-1");
  const cpu = page.locator('[data-metric="cpu_usage"] .metric-echart');
  await page.getByRole("button", { name: "CPU 使用率放大", exact: true }).click();
  await page.getByRole("button", { name: "CPU 使用率向后平移", exact: true }).click();
  const baseline = await windowOf(cpu);
  await page.locator('.cs-appearance > summary').click();
  await page.getByRole("radio", { name: "石墨", exact: true }).check();
  await expect.poll(() => cpu.evaluate(el => {
    const chart = el.getBoundingClientRect();
    const tint = getComputedStyle(document.documentElement).getPropertyValue('--cs-tint').trim();
    return [...el.querySelectorAll('svg path')].some(path => {
      const b = path.getBoundingClientRect();
      return path.getAttribute('fill') === tint && b.height > 0 && b.height <= 20 && b.top > chart.bottom - 30;
    });
  })).toBe(true);
  expect(await windowOf(cpu)).toEqual(baseline);
  await page.screenshot({ path: testInfo.outputPath("chart-graphite.png"), fullPage: true });
});
