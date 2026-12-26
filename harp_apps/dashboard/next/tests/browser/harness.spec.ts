/** What the harness of `pages.spec.ts` catches, on test pages the build never holds. */
import { expect, type Page, test } from "@playwright/test";
import { checkAccessibility, checkException, type Exception } from "./harness/accessibility";
import { answerRecorded } from "./harness/api";
import { pagesOf } from "./harness/pages";
import { checkNoSidewaysScroll } from "./harness/reflow";

const where = { path: "/seeded", state: "loaded", width: 1280 };

const seed = (page: Page, content: string) =>
  page.setContent(`<!doctype html><html lang="en"><head><title>Seeded</title></head><body><main>
    <style>button { width: 48px; height: 48px; margin: 8px }</style><h1>Seeded</h1>${content}</main></body></html>`);

test("a button without a name fails, with what a developer needs to fix it", async ({ page }) => {
  await seed(page, '<button type="button" class="unnamed"></button>');

  const failure = await checkAccessibility(page, where).then(
    () => "passed",
    (error: Error) => error.message,
  );

  expect(failure).toContain("/seeded (state: loaded, 1280px)");
  expect(failure).toContain("button-name (critical)");
  expect(failure).toContain('element: button  <button type="button" class="unnamed">');
  expect(failure).toContain("Element does not have inner text");
  expect(failure).toMatch(/see: https:\/\/dequeuniversity\.com\/rules\/axe\/\S+button-name/);
});

const unnamed = '<button type="button" class="one"></button><button type="button" class="two"></button>';
const exception: Omit<Exception, "element"> = {
  rule: "button-name",
  reason: "seeded",
  issue: "https://github.com/msqd/harp/issues/1795",
  seenOn: where,
};
const outcome = (run: Promise<unknown>) =>
  run.then(
    () => "passed",
    (error: Error) => error.message,
  );

test("an exception holds its rule on its element, and nothing else", async ({ page }) => {
  await seed(page, `${unnamed}<img src="data:,">`);

  const failure = await outcome(checkAccessibility(page, where, [{ ...exception, element: ".one" }]));

  expect(failure).toContain('class="two"');
  expect(failure).toContain("image-alt (critical)");
  expect(failure).not.toContain('class="one"');
});

test("an exception which matches nothing anymore fails", async ({ page }) => {
  await seed(page, unnamed);

  await checkException(page, { ...exception, element: ".one" });
  const failure = await outcome(checkException(page, { ...exception, element: ".gone" }));

  expect(failure).toContain("button-name on .gone");
  expect(failure).toContain("/seeded (state: loaded, 1280px)");
  expect(failure).toContain("remove the exception");
  expect(failure).toContain("https://github.com/msqd/harp/issues/1795");
});

const table = [
  {
    path: "/",
    children: [{ index: true }, { path: "things", children: [{ index: true }, { path: ":id" }] }, { path: "*" }],
  },
];
const examples = { "/things/:id": { example: "/things/42" }, "/*": { example: "/nowhere" } };

test("every page of the route table is opened, a layout being no page of its own", () => {
  expect(pagesOf(table, examples).map(({ route, path }) => [route, path])).toEqual([
    ["/", "/"],
    ["/things", "/things"],
    ["/things/:id", "/things/42"],
    ["/*", "/nowhere"],
  ]);
});

for (const [what, declared, message] of [
  ["a parameter has no example", { "/*": examples["/*"] }, 'add "/things/:id": { example: "/things/…" }'],
  ["an example is another page's", { ...examples, "/things/:id": { example: "/x/1" } }, '"/x/1" does not open it'],
  ["a declared route is gone", { ...examples, "/gone": {} }, '"/gone" is declared, and is no page of src/routes.tsx'],
] as const) {
  test(`the run fails when ${what}`, () => {
    expect(() => pagesOf(table, declared)).toThrow(message);
  });
}

test("a block wider than the screen fails, naming it", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await seed(page, '<div class="wide" style="width: 500px"><div style="width: 100%">inside</div></div>');

  const failure = await outcome(checkNoSidewaysScroll(page, { ...where, width: 390 }));

  expect(failure).toContain("/seeded (state: loaded, 390px): the page scrolls sideways, 508px wide");
  expect(failure).toContain('element: <div class="wide" style="width: 500px">');
  expect(failure).not.toContain("width: 100%");
  expect(failure).toContain("https://www.w3.org/WAI/WCAG22/Understanding/reflow.html");
});

test("a request to the API nothing was recorded for is reported, with what to do", async ({ page }) => {
  const unanswered = await answerRecorded(page);
  await page.goto("/next/transactions");

  await page.evaluate(() => Promise.allSettled([fetch("/api/transactions?page=9"), fetch("/api/nothing")]));

  expect(unanswered.sort()).toEqual([
    expect.stringMatching(/\/api\/nothing$/),
    expect.stringMatching(/page=9[\s\S]*make fixtures/),
  ]);
});
