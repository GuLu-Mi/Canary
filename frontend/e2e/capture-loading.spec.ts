import { expect, test, type Page } from "@playwright/test";
import { sessionDetailFixture } from "../src/test/fixtures";

function gate() {
  let release!: () => void;
  const pending = new Promise<void>(resolve => { release = resolve; });
  return { pending, release };
}

async function mockConnection(page: Page, bootstrap = Promise.resolve(), devices = Promise.resolve()) {
  const requests: string[] = [];
  await page.route("**/api/**", async route => {
    const path = new URL(route.request().url()).pathname;
    requests.push(path);
    let data: unknown = [sessionDetailFixture.session];
    if (path === "/api/bootstrap") {
      await bootstrap;
      data = { app_name: "Canary", adapter_mode: "pymobiledevice3", tunneld_running: true };
    } else if (path === "/api/devices") {
      await devices;
      data = { devices: [], providers: [] };
    } else if (path === "/api/sessions/session-1") {
      data = sessionDetailFixture;
    }
    await route.fulfill({ json: data });
  });
  await page.routeWebSocket("**/ws/**", () => {});
  return requests;
}

for (const width of [1280, 390, 320]) {
  test(`capture fields stay in place while connection checks finish at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 1000 });
    const bootstrap = gate();
    const devices = gate();
    await mockConnection(page, bootstrap.pending, devices.pending);
    await page.goto("/");
    const name = page.getByPlaceholder("例如：5.7版本");
    await expect(name).toBeVisible();
    await name.fill("连接期间填写的任务");
    await expect(page.getByRole("button", { name: "开始采集" })).toBeDisabled();
    const before = await name.boundingBox();
    bootstrap.release();
    await expect(page.getByRole("button", { name: "正在查找…", exact: true })).toBeVisible();
    expect(await name.boundingBox()).toEqual(before);
    devices.release();
    await expect(page.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
    expect(await name.boundingBox()).toEqual(before);
    await expect(name).toHaveValue("连接期间填写的任务");
  });
}

test("capture, archive and report navigation keep the page and recent device results", async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-09-20T12:00:00Z"));
  const requests = await mockConnection(page);
  let documents = 0;
  page.on("request", request => { if (request.resourceType() === "document") documents++; });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
  await page.getByRole("link", { name: "会话档案" }).click();
  await expect(page.getByRole("heading", { name: "会话档案" })).toBeVisible();
  await page.getByRole("link", { name: "查看详情" }).click();
  await expect(page.getByRole("heading", { name: "Baseline session" })).toBeVisible();
  await page.getByRole("link", { name: "返回会话档案" }).click();
  await page.getByRole("link", { name: "创建采集任务" }).click();
  await expect(page.getByRole("heading", { name: "创建采集任务" })).toBeVisible();
  expect(documents).toBe(1);
  expect(requests.filter(path => path === "/api/bootstrap")).toHaveLength(1);
  expect(requests.filter(path => path === "/api/devices")).toHaveLength(1);
  await page.getByRole("button", { name: "刷新设备 ↻" }).click();
  await expect(page.getByRole("button", { name: "刷新设备 ↻" })).toBeEnabled();
  expect(requests.filter(path => path === "/api/bootstrap")).toHaveLength(2);
  expect(requests.filter(path => path === "/api/devices")).toHaveLength(2);
});
