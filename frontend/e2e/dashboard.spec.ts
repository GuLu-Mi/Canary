import { expect, test } from "@playwright/test";

test("foreground detection fills the app picker on both platforms", async ({ page }, testInfo) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: /Test iPhone/ })).toBeVisible();
  await page.getByRole("button", { name: "检测当前应用" }).click();
  await expect(page.locator("#bundle-trigger")).toHaveAccessibleName("Test Shop");
  await expect(page.getByRole("button", { name: "开始采集" })).toBeEnabled();
  await expect(page.getByRole("status").filter({ hasText: "已通过检测选中当前应用" })).toBeVisible();
  await page.getByRole("button", { name: /Test iPhone/ }).click();
  await page.getByRole("option", { name: /Test Android/ }).click();
  await expect(page.locator("#bundle-trigger")).toHaveAccessibleName("请选择应用");
  await page.getByRole("button", { name: "检测当前应用" }).click();
  await expect(page.locator("#bundle-trigger")).toHaveAccessibleName("Canary Test App");
  await expect(page.getByRole("button", { name: "开始采集" })).toBeEnabled();
  await page.screenshot({ path: testInfo.outputPath("foreground-desktop.png"), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.getByRole("button", { name: "检测当前应用" })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("foreground-mobile.png"), fullPage: true });
});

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
      page.getByRole("button", { name: /Test iPhone/ }),
    ).toBeVisible();
    await page.getByRole("button", { name: /请选择应用/ }).click();
    await page.getByRole("option", { name: /Test Shop/ }).click();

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
    name: "还原内存占用缩放",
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
    .getByRole("button", { name: "聚焦CPU 使用率（主进程）", exact: true })
    .click();
  await page.getByRole("combobox", { name: "图表视图" }).selectOption("");
  await expect(cpuReset).toBeEnabled();
  await expect(memoryReset).toBeDisabled();
  await expect(page.locator(".metric-track")).toHaveCount(6);
  expect(
    await page
      .locator(".metric-track")
      .evaluateAll((tracks) =>
        tracks.map((track) => track.getAttribute("data-metric")),
      ),
  ).toEqual([
    "cpu_usage",
    "phys_footprint_mb",
    "resident_size_mb",
    "app_fps",
    "app_network_kbps",
    "app_energy_impact",
  ]);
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
    "sudo '/Applications/Canary Project/.venv/bin/python' -B -m pymobiledevice3 remote tunneld";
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
    route.fulfill({ json: {apps:[{app_id:"com.test",name:"Test App"}],user_id:null} }),
  );
  await page.route("**/api/devices?*", (route) =>
    route.fulfill({
      json: {devices:[
        {
          platform:"ios",state:"ready",device_id: "test-device",
          name: "Test iPhone",
          model: "iPhone",
          os_version: "17.5",
          connection_type: "USB",
        },
      ],providers:[]},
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
  await page.getByRole("button",{name:"请选择应用"}).click();
  await page.getByRole("option",{name:/Test App/}).click();
  running = true;
  await page.getByRole("button", { name: "重新检查连接", exact: true }).click();
  await expect(page.getByText(command)).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "开始采集", exact: true }),
  ).toBeEnabled();
});

test('Android test capture starts with immediately selectable metrics and preserves source definitions', async ({page,request},testInfo) => {
 test.setTimeout(45_000);
 const preparationRequests: string[]=[];
 page.on('request', request=>{if(/\/capabilities|\/preflight/.test(new URL(request.url()).pathname)) preparationRequests.push(request.url());});
 await page.goto('/');
 await page.locator('#device-trigger').click();
 await page.getByRole('option',{name:/Android|Galaxy/}).click();
 await page.getByRole('button',{name:'请选择应用'}).click();
 await page.getByRole('option',{name:/Canary Test App/}).click();
 await expect(page.getByRole('checkbox',{name:'CPU',exact:true})).toBeChecked();
 await expect(page.getByRole('checkbox',{name:'内存',exact:true})).toBeChecked();
 await expect(page.getByRole('checkbox',{name:'屏幕帧率',exact:true})).toBeChecked();
 await expect(page.getByRole('checkbox',{name:'网络',exact:true})).toBeChecked();
 await expect(page.getByRole('checkbox',{name:'耗电',exact:true})).toHaveCount(0);
 await expect(page.getByText(/实验采集|采集进程|帧率来源|渲染图层|显示名称覆盖/)).toHaveCount(0);
 await expect(page.getByText(/remote tunneld/)).toHaveCount(0);
 await page.screenshot({path:testInfo.outputPath('android-setup.png'),fullPage:true});
 const created=page.waitForResponse(response=>new URL(response.url()).pathname==='/api/sessions' && response.request().method()==='POST');
 await page.getByRole('button',{name:'开始采集'}).click();
 const response=await created;
 expect(response.ok()).toBeTruthy();
 expect(preparationRequests).toEqual([]);
 const session=await response.json();
 try {
  await expect(page.locator('[data-metric="android_cpu_usage"]')).toBeVisible();
  await expect(page.locator('[data-metric="android_screen_fps"] .track-label')).toContainText('屏幕帧率');
  await expect(page.locator('[data-metric="android_screen_fps"]')).toContainText('设备屏幕');
  await expect(page.locator('[data-metric="android_surface_fps"], [data-metric="android_hwui_fps"]')).toHaveCount(0);
  await expect.poll(async()=>((await (await request.get(`/api/sessions/${session.id}`)).json()).metrics.android_cpu_usage ?? []).length).toBeGreaterThan(2);
  await expect(page.locator('[data-metric="android_uid_rx_kibps"]')).toHaveCount(0);
  await expect(page.locator('[data-metric="android_uid_total_kibps"]')).toContainText('下载');
  await page.getByRole('button',{name:'停止采集',exact:true}).click();
  await expect.poll(async()=>(await (await request.get(`/api/sessions/${session.id}`)).json()).session.status).toBe('finished');
  await expect(page.getByRole('link',{name:'返回会话档案'})).toBeVisible();
  await page.screenshot({path:testInfo.outputPath('android-detail.png'),fullPage:true});
  await expect(page.locator('.initial-target')).not.toHaveAttribute('open');
  await page.getByText('初始采集目标',{exact:true}).click();
  await expect(page.locator('.initial-target')).toContainText('com.example.canary');
  await page.screenshot({path:testInfo.outputPath('android-initial-target.png'),fullPage:true});
 } finally {
  await request.post(`/api/sessions/${session.id}/stop`);
  await request.delete(`/api/sessions/${session.id}`);
 }
});
