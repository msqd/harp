import { expect, type Page, type Request, test } from "@playwright/test";
import sentry from "../../src/testing/fixtures/system/info/sentry";
import success from "../../src/testing/fixtures/system/info/success";

// No recorded answer makes the shell fail: a version which is not a text does, as any unexpected answer could.
const failing = { version: 5 };

async function open(page: Page, body: object) {
  const requests: Request[] = [];
  page.on("request", (request) => requests.push(request));
  await page.route("**/api/system", (route) => route.fulfill({ json: body }));
  await page.goto("/next/transactions?search=customer");
  return requests;
}

const failure = (page: Page) => page.getByRole("alert").filter({ hasText: "Something went wrong" });
const toSentry = (requests: Request[]) =>
  requests.filter((request) => new URL(request.url()).hostname === "sentry.example.com");
const sdk = (requests: Request[]) => requests.filter((request) => /\/assets\/sentry-/.test(request.url()));

for (const width of [1280, 390]) {
  test(`the error page has no stack trace and fits ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await open(page, { ...success.body, ...failing });

    await expect(failure(page)).toBeVisible();
    await expect(page.getByRole("navigation")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(/TypeError|\.js/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

test("Try again and Home load the application again", async ({ page }) => {
  await open(page, { ...success.body, ...failing });
  await expect(failure(page)).toBeVisible();
  await page.unroute("**/api/system");
  await page.route("**/api/system", (route) => route.fulfill({ json: success.body }));

  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Transactions" })).toBeVisible();
  await expect(page).toHaveURL("/next/transactions?search=customer");
  await expect(failure(page)).toHaveCount(0);
});

test("Home leads to the home page", async ({ page }) => {
  await open(page, { ...success.body, ...failing });

  await failure(page).getByRole("link", { name: "Home" }).click();

  await expect(page).toHaveURL("/next/transactions");
});

test("the error is sent once to the Sentry of the instance, without what the page shows", async ({ page }) => {
  await page.route("https://sentry.example.com/**", (route) => route.fulfill({ json: {} }));

  const requests = await open(page, { ...sentry.body, ...failing });

  await expect(failure(page)).toBeVisible();
  await expect.poll(() => toSentry(requests).length).toBe(1);
  const [request] = toSentry(requests);
  expect(request.url()).toContain("https://sentry.example.com/api/1/envelope/?");
  const event = JSON.parse(request.postData()?.split("\n")[2] ?? "");
  expect(event.exception.values).toHaveLength(1);
  expect(event.exception.values[0]).toMatchObject({ type: "TypeError" });
  // The frames of the built scripts are read, their addresses without the host.
  expect(event.exception.values[0].stacktrace.frames.at(-1).filename).toMatch(/^\/next\/assets\/[\w-]+\.js$/);
  expect(Object.keys(event).sort()).toEqual(
    ["environment", "event_id", "exception", "level", "platform", "release", "sdk", "timestamp"].sort(),
  );
  expect(request.postData()).not.toMatch(/customer|127\.0\.0\.1/);
  expect(await request.headerValue("referer")).toBeNull();
});

test("without a DSN, nothing about Sentry is loaded nor sent", async ({ page }) => {
  const requests = await open(page, { ...success.body, ...failing });

  await expect(failure(page)).toBeVisible();
  await page.waitForLoadState("networkidle");
  expect(sdk(requests)).toEqual([]);
  expect(requests.filter((request) => new URL(request.url()).hostname !== "127.0.0.1")).toEqual([]);
});

for (const [what, address] of [
  ["the SDK", "**/assets/sentry-*.js"],
  ["Sentry", "https://sentry.example.com/**"],
]) {
  test(`with ${what} blocked, the page is the same and nothing is tried again`, async ({ page }) => {
    const errors: Error[] = [];
    page.on("pageerror", (error) => errors.push(error));
    await page.route(address, (route) => route.abort("blockedbyclient"));

    const requests = await open(page, { ...sentry.body, ...failing });

    await expect(failure(page)).toBeVisible();
    await page.waitForLoadState("networkidle");
    expect(sdk(requests)).toHaveLength(1);
    expect(toSentry(requests).length).toBeLessThanOrEqual(1);
    expect(errors).toEqual([]);
  });
}
