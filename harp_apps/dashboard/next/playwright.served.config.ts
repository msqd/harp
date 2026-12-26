import { defineConfig, devices } from "@playwright/test";

// The builds as HARP serves them, login included. `harp-proxy` is the one on the PATH, with both dashboards built: the
// installed wheel in CI, `uv run pnpm test:served` after `make build-frontend` in a working copy.
const url = "http://127.0.0.1:49770";

export default defineConfig({
  testDir: "tests/served",
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  workers: 2,
  reporter: [["list"]],
  use: { baseURL: url, trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "harp-proxy server --file tests/served/harp.yml",
    env: { HARP_NO_UPDATE_CHECK: "1", LOGGING_HTTP: "WARNING" },
    url: `${url}/healthz`,
    reuseExistingServer: false,
  },
});
