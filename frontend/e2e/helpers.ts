import { expect, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const axeSource = readFileSync(createRequire(import.meta.url).resolve("axe-core/axe.min.js"), "utf8");

/** A fresh test user each run (the API keeps per-user data), signed in through the developer form. */
export async function signIn(page: Page, prefix = "e2e") {
  const user = `${prefix}${Date.now().toString(36)}${Math.floor(Math.random() * 1000)}`;
  await page.goto("/sign-in");
  await page.getByLabel("Test user name").fill(user);
  await page.getByRole("button", { name: "Continue" }).click();
  await page.waitForURL("**/vehicles");
  return user;
}

export async function addVehicle(page: Page, name: string) {
  await page.getByRole("button", { name: /Add a vehicle/ }).first().click();
  await page.getByLabel("Make").selectOption({ label: "My car is not listed" });
  await page.getByLabel("Model year").selectOption("2018");
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByRole("button", { name: "Save vehicle" }).click();
  await page.getByRole("link", { name }).waitFor();
}

/** Upload the generated log and open the first report. Returns the report's address. */
export async function uploadAndOpen(page: Page, vehicleName: string) {
  await page.getByRole("link", { name: vehicleName }).click();
  await page.getByRole("link", { name: "Upload a log" }).click();
  await page.getByLabel("Choose a CSV file").setInputFiles("test-results/trip.csv");
  await page.getByRole("link", { name: "Open your report" }).click();
  await page.getByRole("heading", { level: 1 }).waitFor();
  await page.locator(".recharts-wrapper").waitFor();
  return page.url();
}

/** Run axe in the page (colour contrast included, which jsdom cannot do) and return serious or critical problems only. */
export async function seriousViolations(page: Page) {
  await page.evaluate(axeSource);
  const result = await page.evaluate(async () => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const r = await (window as any).axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } });
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return r.violations.filter((v: any) => v.impact === "serious" || v.impact === "critical").map((v: any) => ({ id: v.id, help: v.help, nodes: v.nodes.slice(0, 3).map((n: any) => n.html.slice(0, 140)) }));
  });
  return result as { id: string; help: string; nodes: string[] }[];
}

export async function noHorizontalScroll(page: Page) {
  const w = await page.evaluate(() => ({ scroll: document.documentElement.scrollWidth, inner: window.innerWidth }));
  expect(w.scroll, `${page.url()} is ${w.scroll}px wide in a ${w.inner}px window`).toBeLessThanOrEqual(w.inner);
}

/** Click the real chart at a fraction of its width and height (scrolled into view first, so the click lands inside the window). */
export async function clickChart(page: Page, fx = 0.6, fy = 0.5) {
  const chart = page.locator(".recharts-wrapper");
  await chart.scrollIntoViewIfNeeded();
  const box = (await chart.boundingBox())!;
  await page.mouse.click(box.x + box.width * fx, box.y + box.height * fy);
}
