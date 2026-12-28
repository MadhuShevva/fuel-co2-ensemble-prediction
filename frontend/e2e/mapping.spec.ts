import { expect, test } from "@playwright/test";
import { addVehicle, noHorizontalScroll, seriousViolations, signIn } from "./helpers";

async function openUpload(page: import("@playwright/test").Page, car: string) {
  await page.getByRole("link", { name: car }).click();
  await page.getByRole("link", { name: "Upload a log" }).click();
}

// A log written the way the Torque app writes one: its own column names, speed in mph, pressures in psi, temperatures in °F, its own time format.
// The test file carries the dataset's own values, so the report must match what the unconverted file gives (the Python tests check that number).
test("a Torque-style log goes through the column screen, is analysed, and the choice is saved for next time", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await signIn(page, "map");
  await addVehicle(page, "Torque car");
  await openUpload(page, "Torque car");
  const uploadPage = page.url();
  await page.getByLabel("Choose a CSV file").setInputFiles("test-results/torque.csv");

  await expect(page.getByRole("heading", { name: "Match your columns" })).toBeVisible();
  const table = page.getByRole("table", { name: "Columns we need" });
  await expect(table.getByLabel("Column for Vehicle speed")).toHaveValue("Speed (OBD)(mph)");
  await expect(table.getByLabel("Unit of Vehicle speed")).toHaveValue("mph");
  await expect(table.getByLabel("Unit of Intake manifold pressure")).toHaveValue("psi");
  await expect(page.getByText(/export from/)).toContainText("Torque");

  // the app has no column the suggester trusts for engine temperature, so the screen asks, and will not continue until it is answered
  const go = page.getByRole("button", { name: /Use these columns/ });
  await expect(table.getByLabel("Column for Temperature")).toHaveValue("");
  await expect(go).toBeDisabled();
  expect(await seriousViolations(page), "axe on the mapping screen").toEqual([]);
  await noHorizontalScroll(page);
  await table.getByLabel("Column for Temperature").selectOption("Engine Coolant Temperature(°F)");
  await table.getByLabel("Unit of Temperature").selectOption("F");
  await expect(go).toBeEnabled();

  await go.click();
  await page.getByRole("link", { name: "Open your report" }).click();
  await expect(page.locator(".recharts-wrapper")).toBeVisible();

  // next time the saved choice is offered and used without the screen
  await page.goto(uploadPage);
  await page.getByLabel("Column choice").selectOption({ label: "My log format" });
  await page.getByLabel("Choose a CSV file").setInputFiles("test-results/torque.csv");
  await expect(page.getByRole("heading", { name: "Match your columns" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Open your report" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a log with only the basic signals is told what else the model needs, before anything is uploaded", async ({ page }) => {
  await signIn(page, "basic");
  await addVehicle(page, "Basic car");
  await openUpload(page, "Basic car");
  const basic = "Device Time,Speed (OBD)(mph),Engine RPM(rpm)\n" + Array.from({ length: 60 }, (_, i) => `01-Jan-2022 08:00:${String(i).padStart(2, "0")}.000,${i % 30},${900 + 30 * (i % 30)}`).join("\n") + "\n";
  await page.getByLabel("Choose a CSV file").setInputFiles({ name: "basic.csv", mimeType: "text/csv", buffer: Buffer.from(basic) });
  await expect(page.getByRole("heading", { name: "Match your columns" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
  await expect(page.getByRole("status").filter({ hasText: /needed signal/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open your report" })).toHaveCount(0);
});

test("the mapping screen fits a phone and scrolls its table inside the card, not the page", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await signIn(page, "mapphone");
  await addVehicle(page, "Phone car");
  await openUpload(page, "Phone car");
  await page.getByLabel("Choose a CSV file").setInputFiles("test-results/torque.csv");
  await expect(page.getByRole("heading", { name: "Match your columns" })).toBeVisible();
  await noHorizontalScroll(page);
  expect(await seriousViolations(page)).toEqual([]);
});
