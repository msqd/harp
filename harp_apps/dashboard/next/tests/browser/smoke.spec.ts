import { expect, test } from "@playwright/test";

for (const width of [1280, 390]) {
  test(`the smoke page is styled by lydia and fits ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/next/");

    await expect(page.getByRole("heading", { level: 1, name: "Dashboard" })).toBeVisible();
    // The theme and its font reached the page: without them the bar is transparent and the text in a system font.
    await expect(page.getByRole("navigation")).toHaveCSS("background-color", "rgb(28, 47, 101)");
    await expect(page.locator("body")).toHaveCSS("font-family", /^Lato/);
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.fonts.check("16px Lato"))).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}
