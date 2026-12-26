import { defineConfig, devices } from "@playwright/test";

const url = "http://127.0.0.1:49769/next/";

export default defineConfig({
  testDir: "tests/browser",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 2,
  reporter: [["list"]],
  use: { baseURL: url, trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  // Against the build, not the dev server, whose first page waits for dependencies to be optimised.
  webServer: {
    command: "vite build && vite preview --host 127.0.0.1 --port 49769 --strictPort",
    url,
    reuseExistingServer: false,
  },
});
