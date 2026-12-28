import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

// The second way to add a car: choose the driving log first, say which car it came from, and land in the finished report without choosing the file twice.
test("start from a driving log", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  await signIn(page);
  await page.getByRole("button", { name: /Add a vehicle/ }).first().click();
  await page.getByRole("radio", { name: /Start from a driving log/ }).check();
  const save = page.getByRole("button", { name: /Save vehicle and upload the log/ });
  await expect(save).toBeDisabled();
  await page.getByLabel(/Driving log/).setInputFiles("test-results/trip.csv");
  await expect(page.getByRole("status")).toContainText("trip.csv");
  await page.getByLabel("Make").selectOption("Honda");
  await page.getByLabel("Model", { exact: true }).selectOption("City");
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue("Honda City");
  await expect(save).toBeDisabled();                                          // the model year is not optional
  await page.getByLabel("Model year").selectOption("2022");
  await save.click();
  await page.getByRole("link", { name: "Open your report" }).click();
  await page.locator(".recharts-wrapper").waitFor();
  await page.goto("/vehicles");
  await expect(page.getByText(/Class I · HEV · hybrid · 2022|Class I · ICEV · petrol · 2022/)).toBeVisible();
  expect(errors).toEqual([]);
});

test("the model year cannot be left out", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: /Add a vehicle/ }).first().click();
  await page.getByLabel("Make").selectOption("Maruti Suzuki");
  await page.getByLabel("Model", { exact: true }).selectOption("Swift");
  await expect(page.getByRole("button", { name: "Save vehicle" })).toBeDisabled();
  await expect(page.getByLabel("Model year")).toHaveValue("");
});
