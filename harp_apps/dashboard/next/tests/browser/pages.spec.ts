/** Every page of the route table, in every state and at every width: accessibility and sideways scroll. */
import { expect, type Page, test } from "@playwright/test";
import { checkAccessibility, checkException, placeOf, type Where } from "./harness/accessibility";
import { answerRecorded } from "./harness/api";
import { routes } from "./harness/app";
import { pagesOf } from "./harness/pages";
import { checkNoSidewaysScroll } from "./harness/reflow";
import { everyPage, loaded, type State } from "./harness/states";
import { exceptions, pages } from "./pages";

// A desk, the phone of the issue, and the narrowest width WCAG 1.4.10 asks for.
const PHONE = 390;
const HEIGHTS: Record<number, number> = { 1280: 800, [PHONE]: 844, 320: 844 };
const WIDTHS = Object.keys(HEIGHTS).map(Number);

/** Nothing left to load, to lay out or to move: axe would otherwise measure the colours of a transition. */
async function settle(page: Page) {
  await page.waitForLoadState("networkidle");
  await expect(page.getByRole("heading", { level: 1, includeHidden: true })).toBeVisible();
  await page.evaluate(async () => {
    await document.fonts.ready;
    const ending = document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity);
    await Promise.allSettled(ending.map((animation) => animation.finished));
  });
}

/** What tells about the instance is above every page: the page itself still starts on the first screen. */
async function checkContentInSight(page: Page, where: Where) {
  const below = `${placeOf(where)}: not on the first screen. Make what is above it shorter`;
  // as much as there is to show: the dataset's instance has a warning and a new version to tell of
  await expect(page.getByRole("button", { name: /development-only setting/ })).toBeVisible();
  await expect(page.getByRole("link", { name: "Release notes" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 }), below).toBeInViewport({ ratio: 1 });
  // the first thing the page writes or draws, inside the shell's focus target
  const content = page.locator("main [tabindex='-1'] :not(:has(*))").first();
  await expect(content, below).toBeInViewport({ ratio: 1 });
}

/** Opens a page in a state, then runs the check there. */
async function visit(page: Page, { path, width }: Where, state: State, check: () => Promise<void>) {
  const unanswered = await answerRecorded(page, state.cases);
  await page.setViewportSize({ width, height: HEIGHTS[width] });
  await state.prepare?.(page);
  try {
    await page.goto(`/next${path}`);
    await settle(page);
    if (state.open) {
      await state.open(page);
      await settle(page);
    }
    await check();
  } finally {
    // said even when something failed before: it is often why
    expect.soft(unanswered, "requests to the API no case was recorded for").toEqual([]);
  }
}

test.describe.configure({ mode: "parallel" });

const table = pagesOf(routes, pages);
const statesOf = (states: State[]) => [...everyPage, ...states];

for (const { path, states } of table) {
  for (const state of statesOf(states)) {
    for (const width of state.widths ?? WIDTHS) {
      const where = { path, state: state.name, width };
      test(placeOf(where), async ({ page }) => {
        await visit(page, where, state, async () => {
          // first: what sticks out sideways is also out of sight
          await checkNoSidewaysScroll(page, where);
          if (state === loaded && width === PHONE) {
            await checkContentInSight(page, where);
          }
          await checkAccessibility(page, where, exceptions);
        });
      });
    }
  }
}

for (const exception of exceptions) {
  const { seenOn } = exception;
  test(`${exception.rule} on ${exception.element} is still there (${exception.issue})`, async ({ page }) => {
    const found = table.find(({ path }) => path === seenOn.path);
    const state = statesOf(found?.states ?? []).find(({ name }) => name === seenOn.state);
    expect(state, `no page and state ${placeOf(seenOn)}`).toBeDefined();
    await visit(page, seenOn, state as State, () => checkException(page, exception));
  });
}
