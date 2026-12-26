import { defineConfig, devices } from "@playwright/test";

const url = "http://127.0.0.1:49770";

/** One screenshot per story of the built Storybook. Run it through `bin/runc_visualtests_next`, never on the host. */
export default defineConfig({
  testDir: "tests/visual",
  // A missing reference fails instead of being written.
  updateSnapshots: "none",
  snapshotPathTemplate: "{testDir}/__screenshots__/{arg}{ext}",
  forbidOnly: !!process.env.CI,
  workers: 2,
  reporter: [["list"]],
  use: { baseURL: url, locale: "en-US", timezoneId: "America/Havana" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "vite preview --base / --outDir storybook-static --host 127.0.0.1 --port 49770 --strictPort",
    url,
    reuseExistingServer: false,
  },
});
