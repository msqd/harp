/** What axe does not measure on a phone, asked for by https://github.com/msqd/harp/issues/1795. */
import { expect, test } from "@playwright/test";
import { answerRecorded } from "./harness/api";
import { contrastAsRendered } from "./harness/contrast";

test.use({ viewport: { width: 390, height: 844 } });

test.beforeEach(async ({ page }) => {
  await answerRecorded(page);
  await page.goto("/next/transactions");
});

// WCAG 1.4.11: axe checks the contrast of text only.
test("the icon of the menu button is under 3:1, as lydia 0.13.0 draws it", async ({ page }) => {
  const button = page.getByRole("button", { name: "Open main menu" });
  await expect(button).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  const closed = await contrastAsRendered(button.locator("svg:visible"));
  await button.click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Transactions" })).toBeVisible();
  await page.mouse.move(0, 800);
  await button.blur();
  const open = await contrastAsRendered(button.locator("svg:visible"));

  test.info().annotations.push({ type: "contrast", description: `closed ${closed}, open ${open}` });
  console.log(`menu icon contrast: closed ${closed}:1, open ${open}:1`);
  // Held: `text-primary-200` on `bg-primary-500`, both lydia's, and `NavBar` takes no class for its button
  // (https://github.com/msqd/lydia/issues/652). Once it reaches 3:1 this fails: ask for 3:1 then.
  expect(closed).toBeLessThan(3);
  expect(open).toBeLessThan(3);
});
