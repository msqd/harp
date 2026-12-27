import { expect, type Page, test } from "@playwright/test";

/** Answers the login prompt of the browser, which then keeps the credentials as it does for a person. */
async function login(page: Page, path: string) {
  await page.goto(`http://tester:served@127.0.0.1:49771${path}`);
}

for (const path of ["/next", "/next/", "/next/index.html", "/next/transactions", "/next/assets/gone-12345678.js"]) {
  test(`${path} asks for the login of the dashboard`, async ({ request }) => {
    const [current, next] = await Promise.all([request.get("/"), request.get(path)]);

    expect(next.status()).toBe(401);
    expect(next.headers()["www-authenticate"]).toBe('Basic realm="Harp Dashboard"');
    expect(await next.text()).toBe(await current.text());
    expect(next.headers()["content-security-policy"]).toBe(current.headers()["content-security-policy"]);
  });
}

for (const path of ["/next", "/next/", "/next/index.html", "/next/transactions"]) {
  test(`${path} shows the new dashboard, its policy refusing nothing it needs`, async ({ page }) => {
    const errors: string[] = [];
    page.on("console", (message) => message.type() === "error" && errors.push(message.text()));
    page.on("pageerror", (error) => errors.push(error.message));

    await login(page, path);
    // Again without them in the address, where the browser refuses to `fetch` from.
    await page.goto(path);

    await expect(page.getByRole("heading", { level: 1, name: "Transactions" })).toBeVisible();
    await expect(page).toHaveURL(/\/next\/transactions$/);
    // Asked to the API at its absolute path, with the login of the page.
    await expect(page.getByRole("group", { name: "This instance" })).toContainText("Signed in as tester");
    await expect(page.getByRole("navigation").first()).toHaveCSS("background-color", "rgb(28, 47, 101)");
    await page.evaluate(() => document.fonts.ready);
    expect(await page.evaluate(() => document.fonts.check("16px Lato"))).toBe(true);
    // The browser asks for /favicon.ico by itself; whether the current dashboard has one is not the point here.
    expect(errors.filter((error) => !error.includes("favicon"))).toEqual([]);
  });
}

test("the login given at /next/ opens the API to the page, at its absolute path", async ({ page }) => {
  await login(page, "/next/");
  await page.goto("/next/");

  const answer = await page.evaluate(async () => {
    const response = await fetch("/api/system/");
    return { status: response.status, type: response.headers.get("content-type"), body: await response.json() };
  });

  expect(answer).toMatchObject({ status: 200, type: "application/json", body: { version: expect.any(String) } });
});

test("an unknown address under /next/ is the 404 page of the new dashboard", async ({ page }) => {
  await login(page, "/next/");

  await page.goto("/next/nowhere");

  await expect(page.getByRole("heading", { level: 1, name: "Page not found" })).toBeVisible();
});

test("the entries without a page here lead to the current dashboard", async ({ page }) => {
  await login(page, "/next/");
  await page.goto("/next/");

  await page.getByRole("navigation").first().getByRole("link", { name: "System" }).click();

  await expect(page).toHaveURL(/:49771\/system$/);
  expect(await page.locator("script[src^='/assets/']").count()).toBeGreaterThan(0);
});

test("the current dashboard is still the one at the root", async ({ page }) => {
  await login(page, "/");

  await expect(page).toHaveTitle(/HARP/i);
  expect(await page.locator("script[src^='/assets/']").count()).toBeGreaterThan(0);
});

test("a missing asset is not found, never the page", async ({ page }) => {
  await login(page, "/next/");

  const response = await page.goto("/next/assets/gone-12345678.js");

  expect(response?.status()).toBe(404);
  expect(await response?.text()).toBe("Not found.");
});

test("the licences of the bundled packages and fonts come with the build", async ({ page }) => {
  await login(page, "/next/");

  const response = await page.goto("/next/licenses.txt");

  const text = await response?.text();
  expect(text).toMatch(/^## react-dom - .*\(MIT\)$/m);
  expect(text).toContain("Source: https://github.com/msqd/lydia\n");
  expect(text).toMatch(/^## Fonts: Lato-.*\n\n.*Reserved Font Name "Lato"/m);
});
