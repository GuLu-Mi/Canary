import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import { sessionDetailFixture } from "../src/test/fixtures";

function metricDetail(expanded = false) {
  const detail = structuredClone(sessionDetailFixture);
  detail.definitions.push({
    metric_id: "android_uid_total_kibps", group: "network", label: "网络速率", unit: "KiB/s",
    scope: "app_uid", source: "android.network", order: 51, semantics_version: 1,
    normalization: "bytes/1024/second", aggregation: "rate",
  });
  const definitions = [
    ...detail.definitions,
    ...["android_uid_rx_kibps", "android_uid_tx_kibps"].map(metric_id => ({ metric_id, unit: "KiB/s" })),
  ];
  for (const definition of definitions) {
    const value = expanded ? 123456.78 : 0;
    detail.metrics[definition.metric_id] = [0, value / 2, value].map((sample, index) => ({
      ts: `2026-05-19 12:0${index}:00`, elapsed_sec: index * 60, window_sec: 1,
      value: sample, unit: definition.unit, payload: {},
    }));
    detail.summary[definition.metric_id] = { count: 3, min: 0, max: value, avg: value / 2 };
  }
  return detail;
}

async function geometry(page: Page) {
  return page.locator(".metric-track").evaluateAll(tracks => tracks.map(track => {
    const chart = track.querySelector(".metric-echart, .track-empty")!;
    const bounds = chart.getBoundingClientRect();
    return {
      metric: track.getAttribute("data-metric"),
      top: Math.round(bounds.top + window.scrollY),
      height: Math.round(bounds.height),
      rowHeight: Math.round(track.getBoundingClientRect().height),
    };
  }));
}

for (const width of [1280, 900, 720, 390, 320]) {
  test(`metric charts stay in place when readouts wrap at ${width}px`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height: 850 });
    let socket: WebSocketRoute;
    await page.route("**/api/sessions/session-1", route => route.fulfill({ json: metricDetail() }));
    await page.routeWebSocket("**/ws/sessions/session-1", route => { socket = route; });
    await page.goto("/?session=session-1");
    await expect(page.locator(".metric-echart svg")).toHaveCount(7);
    const baseline = await geometry(page);

    socket!.send(JSON.stringify({ type: "snapshot", detail: metricDetail(true) }));
    const network = page.locator('[data-metric="android_uid_total_kibps"]');
    await expect(network).toContainText("下载 123,456.8");
    await page.screenshot({ path: testInfo.outputPath("wrapped-readouts.png"), fullPage: true });
    expect.soft(await geometry(page), "Long values must not push any chart or resize its row").toEqual(baseline);
    expect.soft(await page.locator(".track-readout").evaluateAll(readouts => readouts.map(readout => ({
      clipped: readout.scrollHeight > readout.clientHeight,
      horizontalOverflow: readout.scrollWidth > readout.clientWidth,
    }))), "Wrapped values should remain fully visible").toEqual(Array(7).fill({ clipped: false, horizontalOverflow: false }));
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);

    await network.locator(".metric-echart").press("Home");
    await expect(network.locator(".track-value")).toHaveText("0.0KiB/s");
    expect.soft(await geometry(page), "Inspecting a shorter historical sample must not move charts").toEqual(baseline);
    await network.locator(".metric-echart").press("End");
    await expect(network.locator(".track-value")).toHaveText("123,456.8KiB/s");
    expect.soft(await geometry(page)).toEqual(baseline);

    const interrupted = metricDetail(true);
    for (const definition of interrupted.definitions) {
      interrupted.metric_states[definition.metric_id] = {
        state: "interrupted", stream_name: definition.metric_id,
        message: "采集中断，正在等待设备重新连接并恢复当前应用的采样数据",
        first_sample_ts: null, last_sample_ts: null, last_event_ts: null,
      };
    }
    socket!.send(JSON.stringify({ type: "snapshot", detail: interrupted }));
    await expect(network.getByRole("status")).toBeVisible();
    expect.soft(await geometry(page), "Multi-line status must fit without moving charts").toEqual(baseline);

    const empty = metricDetail();
    empty.metrics = {};
    socket!.send(JSON.stringify({ type: "snapshot", detail: empty }));
    await expect(page.locator(".track-empty")).toHaveCount(7);
    expect.soft(await geometry(page), "Empty charts must keep the same reserved space").toEqual(baseline);

    socket!.send(JSON.stringify({ type: "snapshot", detail: metricDetail() }));
    await expect(page.locator(".metric-echart svg")).toHaveCount(7);
    expect.soft(await geometry(page), "Recovery must preserve chart positions").toEqual(baseline);

    await page.getByRole("combobox", { name: "图表视图" }).selectOption("android_uid_total_kibps");
    await expect(page.locator(".metric-track")).toHaveCount(1);
    const focusedBaseline = await geometry(page);
    socket!.send(JSON.stringify({ type: "snapshot", detail: interrupted }));
    await expect(network.getByRole("status")).toBeVisible();
    expect.soft(await geometry(page), "Focused charts must also stay fixed").toEqual(focusedBaseline);
  });
}
