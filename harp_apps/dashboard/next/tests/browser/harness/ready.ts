import { expect, type Page, type Request } from "@playwright/test";
import { createQueryClient } from "./app";

/** How many times the application asks for what keeps failing: once, and its retries. */
function triesOfAQuery() {
  const { retry } = createQueryClient().getDefaultOptions().queries ?? {};
  let failures = 0;
  while (typeof retry === "function" && retry(failures, new Error())) {
    failures++;
  }
  return failures + 1;
}

const TRIES = triesOfAQuery();
// Longer than the longest wait between two tries: 1, 2 and 4 s.
const AFTER_A_RETRY = 5_000;

/** How many frames in a row nothing may change in for the page to be still: a transition starts within a few. */
const FRAMES = 10;

/** Whether the page has stopped changing: nothing rewritten and no animation which ends under way, for a few frames. */
const isStill = (page: Page) =>
  page.evaluate(async (frames) => {
    await document.fonts.ready;
    let changed = false;
    const observer = new MutationObserver(() => (changed = true));
    observer.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
    for (let frame = 0; frame < frames; frame++) {
      await new Promise(requestAnimationFrame);
    }
    observer.disconnect();
    const moving = document
      .getAnimations()
      .some((a) => a.playState === "running" && a.effect?.getComputedTiming().iterations !== Infinity);
    return !changed && !moving;
  }, FRAMES);

/**
 * Watches the page from before it loads. Returns the wait for it to be ready to be checked: its title there, no request
 * on its way, nothing changing on screen and no failed request still to be tried again.
 */
export async function watch(page: Page) {
  // Retries are seconds apart: the page's clock is moved past them rather than waited for.
  await page.clock.install();
  const onTheirWay = new Set<Request>();
  const failures = new Map<string, number>();
  // how often it had failed when the clock was last moved
  const waitedFor = new Map<string, number>();
  page.on("request", (request) => onTheirWay.add(request));
  page.on("requestfinished", (request) => onTheirWay.delete(request));
  page.on("requestfailed", (request) => onTheirWay.delete(request));
  page.on("response", (response) => {
    if (response.status() >= 500) {
      failures.set(response.url(), (failures.get(response.url()) ?? 0) + 1);
    }
  });

  const title = page.getByRole("heading", { level: 1, includeHidden: true });

  /** What the page is not ready for yet, `null` once it is. */
  async function pending() {
    if (!(await title.isVisible())) {
      return "no level 1 heading";
    }
    if (onTheirWay.size > 0) {
      return `not answered: ${[...onTheirWay].map((request) => request.url()).join(", ")}`;
    }
    if (!(await isStill(page))) {
      return "the page keeps changing";
    }
    // Over once tried as often as the application does, or once the clock went past a retry without one.
    const retried = [...failures].filter(([url, tries]) => tries < TRIES && tries !== waitedFor.get(url));
    if (retried.length > 0) {
      for (const [url, tries] of retried) {
        waitedFor.set(url, tries);
      }
      await page.clock.runFor(AFTER_A_RETRY);
      return `still retried: ${retried.map(([url]) => url).join(", ")}`;
    }
    return null;
  }

  return async () => {
    await expect
      .poll(pending, { message: "the page is not ready to be checked", intervals: [100], timeout: 15_000 })
      .toBe(null);
  };
}
