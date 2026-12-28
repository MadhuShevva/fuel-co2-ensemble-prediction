import { test } from "@playwright/test";
import { addVehicle, clickChart, noHorizontalScroll, signIn, uploadAndOpen } from "./helpers";

// Gate: no horizontal scrolling on a 360 px wide phone, on any main screen.
test.use({ viewport: { width: 360, height: 740 } });

test("public screens fit a 360 px phone", async ({ page }) => {
  for (const path of ["/", "/sign-in", "/sample"]) {
    await page.goto(path); await page.getByRole("heading").first().waitFor(); await page.waitForTimeout(400);
    await noHorizontalScroll(page);
  }
  await page.goto("/sample"); await page.locator(".recharts-wrapper").waitFor();
  await clickChart(page, 0.5, 0.5);
  await page.getByText(/raises by|lowers by/).first().waitFor();
  await noHorizontalScroll(page);
});

test("signed-in screens fit a 360 px phone", async ({ page }) => {
  await signIn(page); await noHorizontalScroll(page);
  await page.getByRole("button", { name: /Add a vehicle/ }).first().click(); await noHorizontalScroll(page);
  await page.getByLabel("Make").selectOption("Tata"); await page.getByLabel("Model", { exact: true }).selectOption("Tiago"); await noHorizontalScroll(page);
  await page.getByLabel("Model year").selectOption("2020"); await page.getByLabel("Name", { exact: true }).fill("Phone car"); await page.getByRole("button", { name: "Save vehicle" }).click(); await page.getByRole("link", { name: "Phone car" }).waitFor();
  await noHorizontalScroll(page);
  await uploadAndOpen(page, "Phone car"); await noHorizontalScroll(page);
  await page.goBack(); await page.goBack().catch(() => {});
  await page.goto("/account"); await noHorizontalScroll(page);
});
