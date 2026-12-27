/** What the harness of `pages.spec.ts` catches, on test pages the build never holds. */
import { expect, type Page, test } from "@playwright/test";
import { checkAccessibility, checkException, type Exception } from "./harness/accessibility";
import { answerRecorded } from "./harness/api";
import { pagesOf } from "./harness/pages";
import { watch } from "./harness/ready";
import { checkContentInSight, checkNoSidewaysScroll } from "./harness/reflow";
import { instanceUnreachable } from "./harness/states";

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

test("a route which renders at its own address is opened, whatever routes it has", () => {
  const nested = [
    {
      path: "/",
      element: "shell",
      children: [
        { index: true, element: "redirection" },
        { path: "things", element: "list", children: [{ path: ":id", element: "thing" }] },
        { path: "none", element: "page", children: [] },
      ],
    },
  ];

  expect(pagesOf(nested, { "/things/:id": examples["/things/:id"] }).map(({ route }) => route)).toEqual([
    "/",
    "/things",
    "/things/:id",
    "/none",
  ]);
});

test("a layout with no path of its own takes no address over", () => {
  const nested = [
    {
      path: "/things",
      element: "list",
      children: [{ element: "frame", children: [{ path: ":id", element: "thing" }] }],
    },
  ];

  expect(pagesOf(nested, { "/things/:id": examples["/things/:id"] }).map(({ route }) => route)).toEqual([
    "/things",
    "/things/:id",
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

  await page.evaluate(() => Promise.allSettled([fetch("/api/transactions?page=99"), fetch("/api/nothing")]));

  expect(unanswered.sort()).toEqual([
    expect.stringMatching(/\/api\/nothing$/),
    expect.stringMatching(/page=99[\s\S]*make fixtures/),
  ]);
});

test("the page is ready once what a reader opened has faded in", async ({ page }) => {
  const ready = await watch(page);
  // as a dialog does: there at once, transparent, its transition starting some frames later
  await seed(
    page,
    `<button type="button" onclick="later(5, () => (panel.style.opacity = 1))">Open</button>
    <p id="panel" style="opacity: 0; transition: opacity 1s">panel</p>
    <script>const later = (frames, run) => (frames ? requestAnimationFrame(() => later(frames - 1, run)) : run());</script>`,
  );
  await ready();

  await page.getByRole("button", { name: "Open" }).click();
  await ready();

  expect(await page.locator("#panel").evaluate((panel) => getComputedStyle(panel).opacity)).toBe("1");
});

test("the page is ready once the retries of a failing request are over", async ({ page }) => {
  const ready = await watch(page);
  await answerRecorded(page, [["system/info", "internal-error"]]);
  await page.goto("/next/transactions");

  await ready();

  expect(await page.getByRole("alert").isVisible()).toBe(true);
});

test("a failing request which is not tried again, as a change of the reader, holds nothing up", async ({ page }) => {
  const ready = await watch(page);
  await answerRecorded(page, [["transactions/flag.put", "internal-error"]]);
  await page.goto("/next/transactions");
  await ready();

  await page.evaluate(() =>
    fetch("/api/transactions/x/flags/favorite", { method: "PUT", headers: { "Content-Type": "application/json" } }),
  );

  await ready();
});

test("the page is ready once what a reader asked for is answered", async ({ page }) => {
  const ready = await watch(page);
  await page.route("**/seeded-answer", async (route) => {
    // a server slower than the page takes to stop changing
    await new Promise((resolve) => setTimeout(resolve, 1_000));
    await route.fulfill({ body: "answered" });
  });
  await answerRecorded(page);
  await page.goto("/next/transactions");
  await seed(
    page,
    `<button type="button" onclick="fetch('/seeded-answer').then((a) => a.text()).then((t) => (answer.textContent = t))">
      Ask</button><p id="answer">asking</p>`,
  );
  await ready();

  await page.getByRole("button", { name: "Ask" }).click();
  await ready();

  expect(await page.locator("#answer").textContent()).toBe("answered");
});

test("an alert of the page's own is not taken for the shell's", async ({ page }) => {
  // the page's is there at once, the shell's only after a while
  await seed(
    page,
    `<p role="alert">Of the page</p><div role="group" aria-label="This instance"></div><script>
      setTimeout(() => (document.querySelector("[role=group]").innerHTML = '<p role="alert">Of the shell</p>'), 500);
    </script>`,
  );

  await instanceUnreachable.open?.(page);

  expect(await page.getByText("Of the shell").isVisible()).toBe(true);
});

test("a page which starts with a list of options, all in sight, passes", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  // as the shell holds a page
  await seed(page, '<div tabindex="-1"><select aria-label="Status"><option>Any</option></select></div>');

  await checkContentInSight(page, { ...where, width: 390 });
});

test("a page whose content starts below the first screen fails", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await seed(page, '<div tabindex="-1" style="margin-top: 900px"><select aria-label="Status"></select></div>');

  const failure = await outcome(checkContentInSight(page, { ...where, width: 390 }));

  expect(failure).toContain("/seeded (state: loaded, 390px): not on the first screen");
});
