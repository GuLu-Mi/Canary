import { expect, test } from "@playwright/test";

test("dashboard renders local capture controls", async ({ page }, testInfo) => {
  const nodeRequests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname === "/api/nodes")
      nodeRequests.push(request.url());
  });
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "创建采集任务" }),
  ).toBeVisible();
  await expect(page.locator("#refresh-devices-btn")).toBeVisible();
  await expect(page.getByRole("button", { name: "开始采集" })).toBeVisible();
  await expect(page.getByRole("link", { name: "会话档案" })).toBeVisible();
  await expect(page.getByRole("button", { name: "会话对比" })).toBeVisible();
  await expect(page.getByText("Role", { exact: true })).toHaveCount(0);
  await expect(
    page.locator("#nodes-section, #control-mode-banner"),
  ).toHaveCount(0);
  expect(nodeRequests).toEqual([]);
  await page.screenshot({
    path: testInfo.outputPath("local-dashboard.png"),
    fullPage: true,
  });
});

test("local sessions can be captured, stopped, reported, compared, and deleted", async ({
  page,
  request,
}, testInfo) => {
  test.setTimeout(45_000);
  const sessionIds: string[] = [];
  const names = [`Local E2E ${Date.now()} A`, `Local E2E ${Date.now()} B`];
  const nodeRequests: string[] = [];
  page.on("request", (req) => {
    if (new URL(req.url()).pathname === "/api/nodes")
      nodeRequests.push(req.url());
  });
  try {
    await page.goto("/");
    await expect(
      page.getByRole("button", { name: /Mock iPhone/ }),
    ).toBeVisible();
    await page.getByRole("button", { name: /仅采集设备级指标/ }).click();
    await page.getByRole("option", { name: /Demo Shop/ }).click();

    for (const name of names) {
      await page.getByPlaceholder("例如：5.7版本").fill(name);
      const createdResponse = page.waitForResponse(
        (response) =>
          new URL(response.url()).pathname === "/api/sessions" &&
          response.request().method() === "POST",
      );
      await page.getByRole("button", { name: "开始采集" }).click();
      const response = await createdResponse;
      expect(response.ok()).toBeTruthy();
      const { id } = await response.json();
      sessionIds.push(id);
      await expect(
        page.getByRole("heading", { name: "性能轨道" }),
      ).toBeVisible();
      await expect
        .poll(async () => {
          const detail = await (
            await request.get(`/api/sessions/${id}`)
          ).json();
          return detail.metrics.cpu_usage?.length ?? 0;
        })
        .toBeGreaterThan(0);
      const cpuChart = page.locator('[data-metric="cpu_usage"] .metric-echart');
      await expect(cpuChart).toHaveAttribute("_echarts_instance_", /^ec_/);
      const instanceBefore = await cpuChart.getAttribute("_echarts_instance_");
      await page.getByText("外观", { exact: true }).click();
      await page.getByRole("radio", { name: "雾蓝", exact: true }).check();
      await page
        .getByRole("radio", { name: "雾蓝", exact: true })
        .press("Escape");
      await expect(page.locator("html")).toHaveAttribute("data-theme", "mist");
      expect(await cpuChart.getAttribute("_echarts_instance_")).toBe(
        instanceBefore,
      );
      await expect(
        page.getByRole("button", { name: "会话档案" }),
      ).toBeDisabled();
      await expect(
        page.getByRole("heading", { name, exact: true }),
      ).toBeVisible();
      await page.getByRole("button", { name: "停止采集", exact: true }).click();
      await expect
        .poll(
          async () =>
            (await (await request.get(`/api/sessions/${id}`)).json()).session
              .status,
        )
        .toBe("finished");
      await page.locator(".export-menu > summary").click();
      await expect(
        page.getByRole("link", { name: /打印 \/ 保存 PDF/ }),
      ).toHaveAttribute("href", `/reports/${id}?print=1`);
      const downloaded = page.waitForEvent("download");
      await page.getByRole("link", { name: /下载 HTML/ }).click();
      const download = await downloaded;
      expect(download.suggestedFilename()).toBe(`canary-report-${id}.html`);
      const savedReport = testInfo.outputPath(`report-${id}.html`);
      await download.saveAs(savedReport);
      const report = await page.context().newPage();
      await report.goto(`file://${savedReport}`);
      await report.waitForLoadState("load");
      const charts = await report
        .locator(".report-chart-payload")
        .allTextContents();
      expect(charts.length).toBeGreaterThan(0);
      expect(
        charts.some((chart) => JSON.parse(chart).points.length > 0),
      ).toBeTruthy();
      if (sessionIds.length === 1) {
        await report.screenshot({
          path: testInfo.outputPath("local-report.png"),
          fullPage: true,
        });
      }
      await report.close();
      await page.getByRole("button", { name: "创建采集任务" }).click();
    }

    await page.getByRole("button", { name: "会话对比" }).click();
    await page.locator("#compare-left").selectOption(sessionIds[0]);
    await page.locator("#compare-right").selectOption(sessionIds[1]);
    await page.getByRole("button", { name: "对比", exact: true }).click();
    await expect(page.locator("#compare-result")).toContainText("CPU 使用率");
    await expect(page.locator("#compare-result")).toContainText("平均差异");

    await page.goto("/reports");
    for (const [index, name] of names.entries()) {
      const entry = page
        .locator(".report-entry")
        .filter({ has: page.getByText(name, { exact: true }) });
      await expect(entry).toBeVisible();
      await entry.getByRole("button", { name: "删除", exact: true }).click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "确定", exact: true })
        .click();
      await expect(entry).toHaveCount(0);
      expect(
        (await request.get(`/api/sessions/${sessionIds[index]}`)).status(),
      ).toBe(404);
      expect(
        (await request.get(`/reports/${sessionIds[index]}`)).status(),
      ).toBe(404);
    }
    expect(nodeRequests).toEqual([]);
  } finally {
    // Only clean up sessions created by this test, even if an assertion fails.
    for (const id of sessionIds) {
      await request.delete(`/api/sessions/${id}`).catch((error) => {
        console.warn(`Could not clean up test session ${id}:`, error);
      });
    }
  }
});

test("archived charts zoom independently and retain actual endpoints across layouts", async ({
  page,
}, testInfo) => {
  const { sessionDetailFixture } = await import("../src/test/fixtures");
  const detail = structuredClone(sessionDetailFixture);
  detail.session.ended_at = "2026-05-19 12:03:10";
  detail.session.session_name = "三分十秒 · 图表检查";
  for (const points of Object.values(detail.metrics)) {
    const first = points[0];
    for (let seconds = 70; seconds <= 190; seconds += 10) {
      points.push({
        ...first,
        ts: `2026-05-19 12:0${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`,
        value: (first.value ?? 0) + seconds / 10,
      });
    }
  }
  detail.metrics.battery_temp_c = [];
  detail.metric_states = {
    battery_temp_c: {
      state: "unavailable",
      stream_name: "battery",
      first_sample_ts: null,
      last_sample_ts: null,
      last_event_ts: "2026-05-19 12:00:10",
      message: "当前设备未提供实时电池温度，无法采集此指标。",
    },
  };
  await page.route("**/api/sessions/session-1", (route) =>
    route.fulfill({ json: detail }),
  );
  await page.routeWebSocket("**/ws/sessions/session-1", (socket) =>
    socket.close(),
  );
  await page.goto("/?session=session-1");
  const cpu = page.locator('[data-metric="cpu_usage"] .metric-echart');
  const memory = page.locator(
    '[data-metric="phys_footprint_mb"] .metric-echart',
  );
  const cpuReset = page.getByRole("button", {
    name: "还原CPU 使用率缩放",
    includeHidden: true,
  });
  const memoryReset = page.getByRole("button", {
    name: "还原物理内存缩放",
    includeHidden: true,
  });
  await expect(cpu.locator("svg")).toBeVisible();
  await expect(cpu).toContainText("3分10秒");
  const memoryBefore = await memory.locator("svg").textContent();
  await cpu.hover();
  const scrollBefore = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(0, 240);
  await expect
    .poll(() => page.evaluate(() => window.scrollY))
    .toBeGreaterThan(scrollBefore);
  await expect(cpuReset).toBeDisabled();
  await expect(memoryReset).toBeDisabled();
  await cpu.hover();
  await page.keyboard.down("Alt");
  await page.mouse.wheel(0, -400);
  await page.keyboard.up("Alt");
  await expect(cpuReset).toBeEnabled();
  await expect(memoryReset).toBeDisabled();
  expect(await memory.locator("svg").textContent()).toBe(memoryBefore);
  await expect(cpu).not.toContainText("3分10秒");
  await page
    .getByRole("button", { name: "聚焦CPU 使用率", exact: true })
    .click();
  await page.getByRole("combobox", { name: "图表视图" }).selectOption("");
  await expect(cpuReset).toBeEnabled();
  await expect(memoryReset).toBeDisabled();
  await page.getByRole("button", { name: /扩展指标/ }).click();
  await expect(page.locator(".metric-track")).toHaveCount(7);
  await page
    .getByRole("combobox", { name: "图表视图" })
    .selectOption("battery_temp_c");
  await expect(
    page.getByText("当前设备未提供实时电池温度，无法采集此指标。"),
  ).toBeVisible();
  await expect(page.locator(".metric-echart")).toHaveCount(0);
  await page.getByRole("combobox", { name: "图表视图" }).selectOption("");
  await cpuReset.click();
  await expect(cpu).toContainText("3分10秒");
  await expect(page.getByRole("slider", { name: "时间位置" })).toHaveCount(0);
  await page.locator(".export-menu > summary").click();
  await expect(page.getByRole("link", { name: /下载 HTML/ })).toBeVisible();
  await page.locator(".export-menu > summary").press("Escape");
  await expect(page.getByRole("link", { name: /下载 HTML/ })).not.toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("detail-desktop.png"),
    fullPage: true,
  });
  for (const width of [720, 390, 320]) {
    await page.setViewportSize({ width, height: 850 });
    await expect
      .poll(() =>
        page.evaluate(
          () => document.documentElement.scrollWidth <= window.innerWidth,
        ),
      )
      .toBe(true);
    await expect(cpu).toContainText("3分10秒");
  }
  await page.screenshot({
    path: testInfo.outputPath("detail-mobile.png"),
    fullPage: true,
  });
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByRole("button", { name: "创建采集任务", exact: true }).click();
  const captureSize = await page
    .locator("h1")
    .evaluate((el) => getComputedStyle(el).fontSize);
  await page.getByRole("button", { name: "会话对比", exact: true }).click();
  expect(
    await page.locator("h1").evaluate((el) => getComputedStyle(el).fontSize),
  ).toBe(captureSize);
  await page.getByRole("link", { name: "会话档案", exact: true }).click();
  expect(
    await page.locator("h1").evaluate((el) => getComputedStyle(el).fontSize),
  ).toBe(captureSize);
});

test("missing tunnel instructions can be copied and remain until a successful recheck", async ({
  page,
  context,
}, testInfo) => {
  let running = false;
  const command =
    "sudo '/Applications/Canary Project/.venv/bin/python' -m pymobiledevice3 remote tunneld";
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.route("**/api/bootstrap", (route) =>
    route.fulfill({
      json: {
        app_name: "Canary",
        adapter_mode: "pymobiledevice3",
        tunneld_running: running,
        tunneld_command: command,
        default_metrics: ["cpu"],
        session_heartbeat_interval_sec: 15,
      },
    }),
  );
  await page.route("**/api/devices/test-device/apps", (route) =>
    route.fulfill({ json: [] }),
  );
  await page.route("**/api/devices", (route) =>
    route.fulfill({
      json: [
        {
          udid: "test-device",
          name: "Test iPhone",
          product_type: "iPhone",
          product_version: "17.5",
          connection_type: "USB",
        },
      ],
    }),
  );
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "开始采集", exact: true }),
  ).toBeDisabled();
  await expect(page.getByText(command)).toBeVisible();
  await page.getByRole("button", { name: "复制命令", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "已复制", exact: true }),
  ).toBeVisible();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    command,
  );
  await page.getByRole("button", { name: "重新检查连接", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "重新检查连接", exact: true }),
  ).toBeEnabled();
  await expect(page.getByText(command)).toBeVisible();
  await page.screenshot({
    path: testInfo.outputPath("tunnel-instructions.png"),
    fullPage: true,
  });
  running = true;
  await page.getByRole("button", { name: "重新检查连接", exact: true }).click();
  await expect(page.getByText(command)).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "开始采集", exact: true }),
  ).toBeEnabled();
});
