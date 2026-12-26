import { expect, type Page, test } from "@playwright/test";
import success from "../../src/testing/fixtures/system/info/success";

// The preview server has no API: the page is answered what HARP answered when the fixtures were recorded.
test.beforeEach(async ({ page }) => {
  await page.route("**/api/system", (route) => route.fulfill({ status: success.status, json: success.body }));
});

const heading = (page: Page, name: string) => page.getByRole("heading", { level: 1, name });
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
/** The current entry of the menu, and what a reload would forget. */
const current = (page: Page) => page.getByRole("navigation").first().locator("[aria-current=page]");

for (const width of [1280, 390]) {
  test(`the shell is styled by lydia and fits ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/next/");

    await expect(heading(page, "Transactions")).toBeVisible();
    await expect(page.getByRole("link", { name: "Release notes" })).toBeVisible();
    // The theme and its font reached the page: without them the bar is transparent and the text in a system font.
    await expect(page.getByRole("navigation").first()).toHaveCSS("background-color", "rgb(28, 47, 101)");
    await expect(page.locator("body")).toHaveCSS("font-family", /^Lato/);
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.fonts.check("16px Lato"))).toBe(true);
    expect(await fits(page)).toBe(true);

    await page.getByRole("button", { name: "1 development-only setting" }).click();
    const title = page.getByRole("heading", { name: "Development-only settings in use" });
    await expect(title).toBeVisible();
    expect(await fits(page)).toBe(true);
    // A panel to read in: most of a phone's width, and no wider than a paragraph on a desk.
    const panel = () => title.locator("..").boundingBox();
    await expect.poll(async () => (await panel())?.width).toBeGreaterThanOrEqual(Math.min(width - 32, 512));
    await expect.poll(async () => (await panel())?.width).toBeLessThanOrEqual(512);
    const box = await panel();
    const close = await page.getByRole("button", { name: "Close dialog" }).boundingBox();
    expect(close?.y).toBeGreaterThan(box?.y ?? Number.POSITIVE_INFINITY);
    expect(close?.x).toBeLessThan((box?.x ?? 0) + (box?.width ?? 0));
  });
}

test("back, forward and reload keep to the visited views", async ({ page }) => {
  await page.goto("/next/nowhere");
  await page.evaluate(() => Object.assign(window, { loadedOnce: true }));
  await page.getByRole("link", { name: "Go to the transactions" }).click();
  await expect(heading(page, "Transactions")).toBeVisible();

  await page.goBack();
  await expect(heading(page, "Page not found")).toBeVisible();
  await expect(page).toHaveURL("/next/nowhere");

  await page.goForward();
  await expect(heading(page, "Transactions")).toBeVisible();
  await expect(page).toHaveURL("/next/transactions");
  // The history of the router, not three loads of the application.
  expect(await page.evaluate(() => "loadedOnce" in window)).toBe(true);

  await page.reload();
  await expect(heading(page, "Transactions")).toBeVisible();
  await expect(page).toHaveURL("/next/transactions");
  await expect(current(page)).toHaveText("Transactions");
});

for (const path of ["/next/", "/next/index.html"]) {
  test(`${path} opens the transactions`, async ({ page }) => {
    await page.goto(path);

    await expect(heading(page, "Transactions")).toBeVisible();
    await expect(page).toHaveURL("/next/transactions");
    await expect(page).toHaveTitle("Transactions · HARP Dashboard");
  });
}

test("the menu is followed by the keyboard, the focus staying on the entry", async ({ page }) => {
  await page.goto("/next/nowhere");
  await expect(heading(page, "Page not found")).toBeVisible();
  const entry = page.getByRole("navigation").first().getByRole("link", { name: "Transactions" });

  for (const _ of ["brand", "Overview", "Transactions"]) {
    await page.keyboard.press("Tab");
  }
  await expect(entry).toBeFocused();
  await page.keyboard.press("Enter");

  await expect(heading(page, "Transactions")).toBeVisible();
  await expect(entry).toBeFocused();
});

test("the menu of a phone is opened and followed by the keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/next/nowhere");
  await expect(heading(page, "Page not found")).toBeVisible();
  const opener = page.getByRole("button", { name: "Open main menu" });

  await opener.focus();
  await page.keyboard.press("Enter");
  const entry = page.getByRole("navigation").first().getByRole("link", { name: "Transactions" });
  await expect(entry).toBeVisible();
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await expect(entry).toBeFocused();
  await page.keyboard.press("Enter");

  await expect(heading(page, "Transactions")).toBeVisible();
  await expect(entry).toBeHidden();
  await expect(opener).toBeFocused();
});

test("Overview leaves the new dashboard for the current one", async ({ page }) => {
  await page.goto("/next/transactions");

  const request = page.waitForRequest((request) => request.isNavigationRequest());
  await page.getByRole("navigation").first().getByRole("link", { name: "Overview" }).click();

  expect(new URL((await request).url()).pathname).toBe("/");
});

// Neither has a place to break at: the name of a service account, and the version of an untagged build.
const longName = "maximiliane".repeat(8);
const devVersion = "0.14.0.dev134+g0123456789abcdef.d20261227";

const nameAndVersion = {
  what: "an 88 character user name and a development version",
  long: { user: longName, version: devVersion },
};

for (const { width, what, long } of [
  { width: 320, ...nameAndVersion },
  { width: 390, ...nameAndVersion },
  // At 390px it has room for itself.
  { width: 320, what: "a development version", long: { version: devVersion } },
]) {
  test(`with ${what}, the page does not scroll sideways at ${width}px`, async ({ page }) => {
    await page.route("**/api/system", (route) => route.fulfill({ json: { ...success.body, ...long } }));
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/next/");

    await expect(page.getByText(`v${devVersion}`)).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  });
}

test("a user name and a version which do not fit side by side are each kept whole, one under the other", async ({
  page,
}) => {
  // Each has room on a line of its own at 390px.
  const user = "svc-deployment-pipeline";
  await page.route("**/api/system", (route) => route.fulfill({ json: { ...success.body, user, version: devVersion } }));
  await page.setViewportSize({ width: 390, height: 800 });
  await page.goto("/next/");
  const name = page.getByText(`Signed in as ${user}`);
  const version = page.getByText(`v${devVersion}`);
  await expect(version).toBeVisible();
  await page.evaluate(() => document.fonts.ready);

  const lines = (element: Element) =>
    element.getBoundingClientRect().height / parseFloat(getComputedStyle(element).lineHeight);
  expect(await name.evaluate(lines)).toBe(1);
  expect(await version.evaluate(lines)).toBe(1);
  expect((await version.boundingBox())?.y).toBeGreaterThan((await name.boundingBox())?.y ?? Number.POSITIVE_INFINITY);
});
