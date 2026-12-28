import { expect, test } from "@playwright/test";
import { clickChart, seriousViolations, signIn } from "./helpers";

// axe in a real browser: contrast, names, roles. Gate: no serious or critical problem on any main screen.
const check = async (page: import("@playwright/test").Page, name: string) => {
  const v = await seriousViolations(page);
  expect(v, `${name}: ${JSON.stringify(v, null, 1)}`).toEqual([]);
};

test("public screens", async ({ page }) => {
  await page.goto("/"); await page.getByText("A real example").waitFor(); await page.getByRole("link", { name: /Open the full sample report/ }).waitFor();
  await check(page, "landing");
  await page.goto("/sign-in"); await check(page, "sign-in");
  await page.goto("/sample"); await page.locator(".recharts-wrapper").waitFor();
  await check(page, "sample report");
  await clickChart(page, 0.5, 0.5);
  await page.getByText(/raises by|lowers by/).first().waitFor();
  await page.getByRole("button", { name: "Check with a second method" }).click();
  await page.getByText(/second method|LIME/).first().waitFor();
  await check(page, "sample report with a moment and LIME");
});

test("signed-in screens", async ({ page }) => {
  await signIn(page);
  await check(page, "vehicles (empty)");
  await page.getByRole("button", { name: /Add a vehicle/ }).first().click();
  await check(page, "add vehicle form");
  await page.getByRole("radio", { name: /Start from a driving log/ }).check(); await check(page, "add vehicle form, from a log");
  await page.getByRole("radio", { name: /Pick my car/ }).check();
  await page.getByLabel("Make").selectOption("Hyundai"); await page.getByLabel("Model", { exact: true }).selectOption("i20");
  await page.getByLabel("Fuel", { exact: true }).selectOption("diesel"); await page.getByLabel("Model year").selectOption("2021");
  await check(page, "add vehicle form, filled in");
  await page.getByLabel("Name", { exact: true }).fill("A11y car");
  await page.getByRole("button", { name: "Save vehicle" }).click(); await page.getByRole("link", { name: "A11y car" }).waitFor();
  await check(page, "vehicles (one with a warning)");
  await page.getByRole("link", { name: "A11y car" }).click(); await page.getByRole("heading", { name: "Reports", exact: true }).waitFor();
  await check(page, "vehicle page");
  await page.getByRole("link", { name: "Upload a log" }).click(); await check(page, "upload");
  // a file with an unfamiliar header opens the column-matching screen; one with the three basic names but little else is refused with a list of what is missing
  await page.getByLabel("Choose a CSV file").setInputFiles({ name: "x.csv", mimeType: "text/csv", buffer: Buffer.from("a,b\n1,2\n".repeat(80)) });
  await page.getByRole("heading", { name: "Match your columns" }).waitFor(); await check(page, "column matching");
  await page.getByRole("button", { name: "Cancel" }).click();
  await page.getByLabel("Choose a CSV file").setInputFiles({ name: "thin.csv", mimeType: "text/csv", buffer: Buffer.from("DateTime,Vehicle Speed [km.h-1],Engine Speed [rpm]\n" + Array.from({ length: 60 }, (_, i) => `2022-01-01 08:00:${String(i).padStart(2, "0")},${i % 30},${900 + i}`).join("\n") + "\n") });
  await page.getByRole("alert", { name: /Problems that stopped/ }).waitFor(); await check(page, "upload with problems");
  await page.goto("/account"); await page.getByRole("heading", { name: "Account", exact: true }).waitFor(); await check(page, "account");
  await page.goto("/vehicles"); await page.getByRole("link", { name: "A11y car" }).click();
  await page.getByRole("link", { name: "Upload a log" }).click();
  await page.getByLabel("Choose a CSV file").setInputFiles("test-results/trip.csv");
  await page.getByRole("link", { name: "Open your report" }).click();
  await page.locator(".recharts-wrapper").waitFor(); await check(page, "own report");
});

test("keyboard only: the highest moments and the second box explain a moment without a mouse", async ({ page }) => {
  await page.goto("/sample"); await page.getByRole("heading", { name: "Highest moments" }).waitFor();
  await page.getByRole("button", { name: /peak/ }).first().focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Why this moment?" })).toBeVisible();
});

test("the chart has a text alternative and every line has a text name", async ({ page }) => {
  await page.goto("/sample"); await page.locator(".recharts-wrapper").waitFor();
  await expect(page.getByRole("img", { name: /Line chart of the estimated emission rate/ })).toBeVisible();
  for (const n of ["Estimate now", "5-second forecast"]) await expect(page.getByLabel(n)).toBeChecked();
});
