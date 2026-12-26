// Takes the dashboard captures of the docs. Run by `python -m docs._captures`:
//
//   node capture.mjs <base-url> <output-dir> <now> <details-transaction-id>
//
// Playwright is the one of the dashboard frontend, nothing else to install than its chromium.
import { createRequire } from "node:module"
import path from "node:path"
import { fileURLToPath } from "node:url"

const here = path.dirname(fileURLToPath(import.meta.url))
const require = createRequire(path.join(here, "../../harp_apps/dashboard/frontend/"))
const { chromium } = require("@playwright/test")

const [baseURL, outDir, now, detailsId] = process.argv.slice(2)

const shots = [
  // Whole: the history chart and its date axis end below the fold.
  { name: "overview", path: "/", whole: true },
  { name: "transactions", path: "/transactions" },
  { name: "transactions-details", path: `/transactions/${detailsId}` },
  { name: "system-settings", path: "/system", tab: "Settings" },
  { name: "system-storage", path: "/system", tab: "Storage" },
  { name: "system-dependencies", path: "/system", tab: "Dependencies" },
]

const browser = await chromium.launch({
  args: ["--disable-gpu", "--force-color-profile=srgb", "--font-render-hinting=none"],
})
const context = await browser.newContext({
  baseURL,
  viewport: { width: 1280, height: 800 },
  colorScheme: "light",
  locale: "en-US",
  timezoneId: "UTC",
  reducedMotion: "reduce",
  deviceScaleFactor: 1,
})
await context.addInitScript(() => {
  // No animation, no caret: a capture must not depend on the instant it is taken.
  const style = document.createElement("style")
  style.textContent =
    "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}"
  document.addEventListener("DOMContentLoaded", () => document.head.appendChild(style))
})

try {
  for (const shot of shots) {
    const page = await context.newPage()
    // Fixed, not running: "14 minutes ago" must not turn into 15 because the machine was slow.
    await page.clock.setFixedTime(new Date(now))
    await page.goto(shot.path, { waitUntil: "networkidle" })
    if (shot.tab) await page.getByRole("tab", { name: shot.tab }).click()
    await page.waitForLoadState("networkidle")
    // The charts draw themselves from scripts, after the data is in.
    await page.waitForTimeout(2000)
    if (shot.whole) {
      // The layout scrolls its content inside the window, a full page screenshot would stop at the fold too.
      const hidden = await page
        .locator("div.overflow-y-auto")
        .evaluate((content) => content.scrollHeight - content.clientHeight)
      const { width, height } = page.viewportSize()
      await page.setViewportSize({ width, height: height + hidden })
      await page.waitForTimeout(2000)
    }
    await page.screenshot({ path: path.join(outDir, `${shot.name}.png`) })
    await page.close()
  }
} finally {
  await browser.close()
}
