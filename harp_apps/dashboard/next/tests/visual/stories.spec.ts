import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "@playwright/test";

const { entries } = JSON.parse(readFileSync("storybook-static/index.json", "utf8")) as {
  entries: Record<string, { id: string; type: "story" | "docs" }>;
};
const stories = Object.values(entries).filter((entry) => entry.type === "story");

for (const { id } of stories) {
  test(id, async ({ page }) => {
    await page.goto(`/iframe.html?id=${id}&viewMode=story`);
    await page.locator("#storybook-root > *").first().waitFor();
    await page.evaluate(() => document.fonts.ready);
    // A list still asking for its rows is not what its story shows.
    await expect(page.locator("[aria-busy=true]")).toHaveCount(0);

    await expect(page).toHaveScreenshot(`${id}.png`, { fullPage: true });
  });
}

// Playwright never looks at a reference no test asks for: a deleted or renamed story would leave it behind.
test("every reference screenshot belongs to a story", () => {
  const known = new Set(stories.map(({ id }) => `${id}.png`));

  expect(readdirSync("tests/visual/__screenshots__").filter((file) => !known.has(file))).toEqual([]);
});
