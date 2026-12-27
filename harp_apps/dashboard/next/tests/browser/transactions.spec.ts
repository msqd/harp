import { expect, type Page, test } from "@playwright/test";
import info from "../../src/testing/fixtures/system/info/success";
import searchedFacets from "../../src/testing/fixtures/transactions/filters/search";
import facets from "../../src/testing/fixtures/transactions/filters/success";
import flagged from "../../src/testing/fixtures/transactions/flag.put/success";
import filtered from "../../src/testing/fixtures/transactions/list/filtered";
import post from "../../src/testing/fixtures/transactions/list/method-post";
import page2 from "../../src/testing/fixtures/transactions/list/page-2";
import page2Cursor from "../../src/testing/fixtures/transactions/list/page-2-cursor";
import search from "../../src/testing/fixtures/transactions/list/search";
import list from "../../src/testing/fixtures/transactions/list/success";

const newest = list.body.items[0].id;
const recorded = new Map(
  [list, page2, page2Cursor, search, post, filtered, facets, searchedFacets].map((answer) => [
    answer.request.url,
    answer,
  ]),
);
/** The queries of the list the page sent, in order. */
let asked: string[];

// The preview server has no API: the page is answered what HARP answered when the fixtures were recorded.
test.beforeEach(async ({ page }) => {
  asked = [];
  await page.route("**/api/system", (route) => route.fulfill({ status: info.status, json: info.body }));
  await page.route("**/api/transactions**", (route) => {
    const { pathname, search: query } = new URL(route.request().url());
    if (route.request().method() === "PUT") {
      return route.fulfill({ status: flagged.status, json: flagged.body });
    }
    if (pathname === "/api/transactions") {
      asked.push(query);
    }
    const answer = recorded.get(pathname + query);
    return answer ? route.fulfill({ status: answer.status, json: answer.body }) : route.abort();
  });
});

const rows = (page: Page) => page.getByRole("grid").locator("tbody tr");
const searchBox = (page: Page) => page.getByRole("textbox", { name: "Search transactions" });
const currentPage = (page: Page) => page.locator("main [aria-current=page]:visible").first();

test("a copied address opens the same page and search", async ({ page }) => {
  await page.goto(`/next/transactions?page=2&cursor=${newest}`);

  await expect(rows(page)).toHaveCount(page2Cursor.body.items.length);
  await expect(currentPage(page)).toHaveText("2");

  await page.goto("/next/transactions?search=nostore");

  await expect(rows(page)).toHaveCount(search.body.items.length);
  await expect(searchBox(page)).toHaveValue("nostore");
});

test("Back after a page click shows page 1 again, one history entry further", async ({ page }) => {
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  const entries = await page.evaluate(() => history.length);

  await page.getByRole("button", { name: "2", exact: true }).first().click();
  await expect(rows(page)).toHaveCount(page2Cursor.body.items.length);
  await expect(page).toHaveURL(`/next/transactions?page=2&cursor=${newest}`);
  expect(await page.evaluate(() => history.length)).toBe(entries + 1);

  await page.goBack();
  await expect(rows(page)).toHaveCount(40);
  await expect(page).toHaveURL("/next/transactions");
});

test("Back and Forward after a search restore the box, one history entry per search", async ({ page }) => {
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  const entries = await page.evaluate(() => history.length);

  await searchBox(page).pressSequentially("nostore");
  await expect(page).toHaveURL("/next/transactions");
  await searchBox(page).press("Enter");

  await expect(rows(page)).toHaveCount(search.body.items.length);
  expect(await page.evaluate(() => history.length)).toBe(entries + 1);

  await page.goBack();
  await expect(rows(page)).toHaveCount(40);
  await expect(searchBox(page)).toHaveValue("");

  await page.goForward();
  await expect(searchBox(page)).toHaveValue("nostore");
});

test("a live update moves neither the scroll nor the focus", async ({ page }) => {
  await page.clock.install();
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  const star = rows(page).nth(20).getByRole("button");
  await star.focus();
  await page.evaluate(() => window.scrollBy(0, 40));
  const scrolled = await page.evaluate(() => window.scrollY);

  await page.clock.fastForward("00:11");

  await expect.poll(() => asked.length).toBe(2);
  await expect(star).toBeFocused();
  expect(await page.evaluate(() => window.scrollY)).toBe(scrolled);
});

test("the rows kept while a page loads stay in place, said to be the previous ones wherever one reads", async ({
  page,
}) => {
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  let release = () => {};
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/transactions?page=2**", async (route) => {
    await released;
    await route.fallback();
  });
  const top = () =>
    rows(page)
      .first()
      .evaluate((row) => row.getBoundingClientRect().top + window.scrollY);
  const before = await top();

  await page.getByRole("button", { name: "2", exact: true }).last().click();

  const notice = page.getByText("These rows are the previous ones.");
  await expect(notice).toBeInViewport({ ratio: 1 });
  expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  expect(await top()).toBe(before);
  release();
  await expect(rows(page)).toHaveCount(page2Cursor.body.items.length);
  await expect(notice).toHaveCount(0);
});

test("every control of the list works from the keyboard", async ({ page }) => {
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);

  const star = page.getByRole("button", { name: "Favourite GET /logo.png" });
  await star.focus();
  await page.keyboard.press("Space");
  await expect(star).toHaveAttribute("aria-pressed", "true");

  await page.getByRole("button", { name: "Pause live updates" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Live updates paused")).toBeVisible();

  // Past the box: its button, the filters, then the two which act on the updates.
  await searchBox(page).focus();
  for (const name of ["Search with Enter", "Filters", "Refresh transactions", "Resume live updates"]) {
    await page.keyboard.press("Tab");
    await expect(page.getByRole("button", { name })).toBeFocused();
  }

  await page.route("**/transactions/*", (route) =>
    route.request().resourceType() === "document" ? route.fulfill({ body: "detail" }) : route.fallback(),
  );
  await rows(page).first().focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(`/transactions/${newest}$`));
});

for (const width of [1280, 390]) {
  test(`a row reads at ${width}px, without a horizontal scroll`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 });
    await page.goto("/next/transactions");
    await expect(rows(page)).toHaveCount(40);
    const first = rows(page).first();

    for (const value of ["POST", "/orders", "201 Created", /125\sms/]) {
      await expect(first.getByText(value, { exact: typeof value === "string" }).first()).toBeVisible();
    }
    await expect(first.getByText(/2026/)).toBeVisible({ visible: width > 640 });
    await expect(first.getByRole("button", { name: "Favourite POST /orders" })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    // Nothing is cut either: the list does not scroll inside the page.
    const spills = (grid: Element) => {
      const around = grid.parentElement;
      return around === null || around.scrollWidth > around.clientWidth;
    };
    expect(await page.getByRole("grid").evaluate(spills)).toBe(false);
  });
}

const panel = (page: Page) => page.getByRole("region", { name: "Filters" });
const box = (page: Page, name: RegExp) => panel(page).getByRole("checkbox", { name });
const entries = (page: Page) => page.evaluate(() => history.length);

test("a copied address with filters opens the same list and the same boxes, reloaded too", async ({ page }) => {
  await page.goto(filtered.request.url.replace("/api", "/next"));

  for (const _ of ["opened", "reloaded"]) {
    await expect(rows(page)).toHaveCount(filtered.body.items.length);
    for (const name of [/^orders/, /^POST/, /^PUT/, /^2xx/, /^env=staging/]) {
      await expect(box(page, name)).toBeChecked();
    }
    await expect(box(page, /^GET/)).not.toBeChecked();
    await expect(panel(page).getByText("Scores from 93 to 100")).toBeVisible();
    await page.reload();
  }
});

test("Back and Forward after a filter change restore the list and its boxes, one history entry further", async ({
  page,
}) => {
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  const before = await entries(page);

  // its label: it covers the row, the box included
  await panel(page).locator("label", { hasText: "POST" }).click();
  await expect(rows(page)).toHaveCount(post.body.items.length);
  await expect(page).toHaveURL("/next/transactions?method=POST");
  expect(await entries(page)).toBe(before + 1);

  await page.goBack();
  await expect(rows(page)).toHaveCount(40);
  await expect(box(page, /^POST/)).not.toBeChecked();

  await page.goForward();
  await expect(rows(page)).toHaveCount(post.body.items.length);
  await expect(box(page, /^POST/)).toBeChecked();
});

test("a drag over the scores makes one history entry, and arrow keys pressed in a row another", async ({ page }) => {
  await page.route("**/api/transactions?tpdex**", (route) => route.fulfill({ json: list.body }));
  await page.goto("/next/transactions");
  await expect(rows(page)).toHaveCount(40);
  const before = await entries(page);
  const thumb = panel(page).getByRole("slider", { name: "TPDEX, maximum" });
  await thumb.scrollIntoViewIfNeeded();
  const track = await thumb.boundingBox();
  if (!track) {
    throw new Error("The slider is not drawn");
  }
  const at = (rating: number) => track.x + 8 + ((track.width - 16) * rating) / 8;
  const y = track.y + track.height / 2;

  await page.mouse.move(at(8), y);
  await page.mouse.down();
  for (const rating of [7, 6, 5, 4]) {
    await page.mouse.move(at(rating), y, { steps: 3 });
  }
  await expect(page).toHaveURL("/next/transactions");
  await page.mouse.up();
  await expect(page).toHaveURL("/next/transactions?tpdexmin=69");
  expect(await entries(page)).toBe(before + 1);

  await thumb.focus();
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("ArrowLeft");
  await expect(page).toHaveURL("/next/transactions?tpdexmin=93");
  expect(await entries(page)).toBe(before + 2);
});

test("on a phone the list comes first, and the filters are opened and closed from the keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/next/transactions?method=POST");
  await expect(rows(page).first()).toBeInViewport();
  await expect(panel(page)).toBeHidden();

  const toggle = page.getByRole("button", { name: "Filters (1 active)" });
  await toggle.focus();
  await page.keyboard.press("Enter");
  await expect(box(page, /^POST/)).toBeChecked();

  await page.getByRole("button", { name: "Show the list" }).focus();
  await page.keyboard.press("Enter");
  await expect(panel(page)).toBeHidden();
  await expect(toggle).toBeFocused();
  await expect(rows(page).first()).toBeInViewport();
});
