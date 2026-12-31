import { defineConfig } from "@playwright/test";

// End-to-end browser suite for the IHSA 2.0 flagship demo (Phase 8). It drives the real app against a running
// backend with a fresh synthetic database; see e2e/README.md. Nothing here talks to an external service.
const API = process.env.E2E_API_BASE_URL ?? "http://127.0.0.1:8720/api/v1";
// Another port lets the tests run while the app is open: E2E_WEB_PORT, with the same port in --cors-origin.
const WEB_PORT = process.env.E2E_WEB_PORT ?? "5173";

export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 30_000 },
  fullyParallel: false,
  workers: 1, // the steps share one database and run in order
  reporter: [["list"], ["html", { open: "never", outputFolder: "e2e-report" }]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    // The locally installed Chrome by default, so no browser download is needed; CI can set E2E_CHANNEL="".
    channel: process.env.E2E_CHANNEL ?? "chrome",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `npm run dev -- --port ${WEB_PORT}`,
    url: `http://localhost:${WEB_PORT}`,
    reuseExistingServer: false,
    env: { VITE_API_BASE_URL: API, VITE_API_TIMEOUT_MS: "120000" },
    timeout: 60_000,
  },
});
