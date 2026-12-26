import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";

// The browser tests need the API (developer sign-in, model bundles installed) and the web app in development mode.
// Locally both are started for you unless they are already running. Uses the system Chrome when there is one so no browser download is needed.
const chrome = process.env.CHROME_PATH ?? ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find(existsSync);
export default defineConfig({
  testDir: "e2e", timeout: 120_000, expect: { timeout: 15_000 }, fullyParallel: false, workers: 1, retries: 0,
  reporter: [["list"]],
  globalSetup: "./e2e/global-setup.ts",
  use: { baseURL: "http://localhost:5173", headless: true, launchOptions: { executablePath: chrome, args: ["--no-sandbox"] }, trace: "off", screenshot: "only-on-failure" },
  webServer: [
    { command: "cd .. && AUTH_MODE=dev FUELCO2_DATA_DIR=/tmp/fuelprint-e2e PYTHONPATH=src:backend python -m uvicorn fuelco2_api.app:app_factory --factory --port 8000", url: "http://localhost:8000/api/v1/health", reuseExistingServer: true, timeout: 120_000 },
    { command: "npx vite --port 5173", url: "http://localhost:5173", reuseExistingServer: true, timeout: 60_000 },
  ],
});
