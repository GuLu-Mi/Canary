import { expect, test } from "@playwright/test";

test("dashboard renders the existing workflow controls", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Canary|iOS/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: "设备与会话" })).toBeVisible();
  await expect(page.getByRole("button", { name: "刷新设备" })).toBeVisible();
  await expect(page.getByRole("button", { name: "开始采集" })).toBeVisible();
  await expect(page.getByRole("button", { name: "采集报告" })).toBeVisible();
  await expect(page.getByRole("button", { name: "会话对比" })).toBeVisible();
});

test("mock session can start and show live detail", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: /Mock iPhone|先选择设备/i })).toBeVisible();
  await page.getByRole("button", { name: /仅采集设备级指标|先选择设备/ }).click();
  await page.getByRole("option", { name: /Demo Shop/ }).click();
  await page.getByPlaceholder("例如：5.7版本").fill("E2E Mock Session");
  await page.getByRole("button", { name: "开始采集" }).click();
  await expect(page.getByRole("heading", { name: "指标曲线" })).toBeVisible();
  await expect(page.getByRole("button", { name: /停止|停止中/ })).toBeVisible();
});
