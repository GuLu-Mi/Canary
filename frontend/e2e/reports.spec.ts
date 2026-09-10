import { expect, test } from "@playwright/test";

test("reports page renders React report list shell", async ({ page }) => {
  await page.goto("/reports");
  await expect(page.getByRole("heading", { name: "会话档案" })).toBeVisible();
  await expect(page.getByText(/共 \d+ 条/)).toBeVisible();
});
