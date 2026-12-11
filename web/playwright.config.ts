import { defineConfig, devices } from "@playwright/test";

/**
 * Browser tests. Global setup starts uvicorn (atlas.api:app) serving the built web/dist on PORT;
 * teardown stops it. From web/:  npm run build && npx playwright install chromium && npm run test:e2e
 */
const PORT = 8788;
export const BASE_URL = `http://localhost:${PORT}`;

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [["list"], ["html", { outputFolder: "playwright-report", open: "never" }]],
  globalSetup: "./tests/e2e/global-setup.ts",
  globalTeardown: "./tests/e2e/global-teardown.ts",
  use: { baseURL: BASE_URL, serviceWorkers: "block", trace: "on-first-retry" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "mobile", use: { ...devices["Pixel 5"], viewport: { width: 390, height: 844 }, isMobile: true } },
  ],
});
