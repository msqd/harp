import { expect, type Page } from "@playwright/test";
import { placeOf, type Where } from "./accessibility";

/** Fails when the page scrolls sideways (WCAG 1.4.10), naming the outermost elements which stick out. */
export async function checkNoSidewaysScroll(page: Page, where: Where) {
  const overflow = await page.evaluate(() => {
    const { clientWidth, scrollWidth } = document.documentElement;
    const sticksOut = (element: Element) => element.getBoundingClientRect().right > clientWidth;
    const elements = [...document.body.querySelectorAll("*")]
      .filter((element) => sticksOut(element) && !(element.parentElement && sticksOut(element.parentElement)))
      // its opening tag: what is inside does not help to find it
      .map((element) => element.outerHTML.slice(0, element.outerHTML.indexOf(">") + 1));
    return scrollWidth > clientWidth ? { scrollWidth, elements } : null;
  });
  if (overflow) {
    throw new Error(
      [
        `${placeOf(where)}: the page scrolls sideways, ${overflow.scrollWidth}px wide`,
        ...overflow.elements.map((element) => `  element: ${element}`),
        "  do: let it wrap or shrink (flex-wrap, min-w-0, wrap-anywhere), or give a table or code its own scroll box",
        "  see: https://www.w3.org/WAI/WCAG22/Understanding/reflow.html",
      ].join("\n"),
    );
  }
}

/** Fails when the title of the page, or what it first writes or draws, is below the first screen. */
export async function checkContentInSight(page: Page, where: Where) {
  const below = `${placeOf(where)}: not on the first screen. Make what is above it shorter`;
  await expect(page.getByRole("heading", { level: 1 }), below).toBeInViewport({ ratio: 1 });
  // inside the shell's focus target; a list of options stands for its options, which have no box
  const content = page.locator("main [tabindex='-1'] :is(select, :not(:has(*), option))").first();
  await expect(content, below).toBeInViewport({ ratio: 1 });
}
