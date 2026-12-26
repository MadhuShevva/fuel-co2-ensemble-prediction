import { expect, test } from "@playwright/test";
import { addVehicle, clickChart, signIn, uploadAndOpen } from "./helpers";

// The path the spec names: sign in, add a vehicle, upload a log, see the report, click a moment, ask three questions, delete the report.
test("main path", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));

  await signIn(page);
  await addVehicle(page, "Browser test car");
  await uploadAndOpen(page, "Browser test car");

  // click the real chart: the explanation of that second appears
  await clickChart(page, 0.6, 0.5);
  await expect(page.getByRole("heading", { name: "Why this moment?" })).toBeVisible();
  await expect(page.getByText(/raises by|lowers by/).first()).toBeVisible();

  // three questions: the suggested one, a typed one, and one that is off topic (which must be refused, not answered)
  const chat = page.getByRole("region", { name: "Ask about this report" });
  await chat.getByRole("button", { name: /main problems/ }).click();
  await expect(chat.getByText(/Written from fixed rules/).first()).toBeVisible();
  await chat.getByLabel("Your question").fill("What is the best thing I can change?");
  await chat.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(chat.getByText("What is the best thing I can change?")).toBeVisible();
  await expect(chat.locator('[role="log"] >> text=/Fuelprint/')).toHaveCount(2, { timeout: 30_000 });
  await chat.getByLabel("Your question").fill("What is the capital of France?");
  await chat.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(chat.getByText(/I can only help with your analysed drives/)).toBeVisible();

  // the report survives a reload, with its conversation
  await page.reload();
  await expect(page.getByText("What is the capital of France?")).toBeVisible();

  // delete it: the CO2 report goes, the vehicle page says so
  await page.getByRole("button", { name: "Delete this report" }).click();
  await page.getByRole("button", { name: "Yes, delete it" }).click();
  await expect(page.getByRole("heading", { name: "Reports" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("a file with other column names is not guessed at: the person is asked, and nothing is analysed", async ({ page }) => {
  await signIn(page);
  await addVehicle(page, "Bad file car");
  await page.getByRole("link", { name: "Bad file car" }).click();
  await page.getByRole("link", { name: "Upload a log" }).click();
  await page.getByLabel("Choose a CSV file").setInputFiles({ name: "notes.csv", mimeType: "text/csv", buffer: Buffer.from("name,colour\nbob,red\n".repeat(80)) });
  await expect(page.getByRole("heading", { name: "Match your columns" })).toBeVisible();
  await expect(page.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
  await expect(page.getByRole("link", { name: "Open your report" })).toHaveCount(0);
});

test("a file the model cannot use is explained in words and nothing is analysed", async ({ page }) => {
  await signIn(page);
  await addVehicle(page, "Thin file car");
  await page.getByRole("link", { name: "Thin file car" }).click();
  await page.getByRole("link", { name: "Upload a log" }).click();
  const thin = "DateTime,Vehicle Speed [km.h-1],Engine Speed [rpm]\n" + Array.from({ length: 60 }, (_, i) => `2022-01-01 08:00:${String(i).padStart(2, "0")},${i % 30},${900 + i}`).join("\n") + "\n";
  await page.getByLabel("Choose a CSV file").setInputFiles({ name: "thin.csv", mimeType: "text/csv", buffer: Buffer.from(thin) });
  const box = page.getByRole("alert", { name: /Problems that stopped/ });
  await expect(box).toBeVisible();
  await expect(box).toContainText(/has no column for/);
  await expect(box).toContainText(/Choose them in the column step/);                       // the message itself says what to do
  await expect(page.getByRole("button", { name: "Match the columns myself" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open your report" })).toHaveCount(0);
});

test("one person cannot open another person's report", async ({ page, browser }) => {
  await signIn(page, "owner");
  await addVehicle(page, "Private car");
  const url = await uploadAndOpen(page, "Private car");
  const other = await (await browser.newContext()).newPage();
  await signIn(other, "intruder");
  await other.goto(url);
  await expect(other.getByRole("alert")).toContainText(/could not find/i);
});
