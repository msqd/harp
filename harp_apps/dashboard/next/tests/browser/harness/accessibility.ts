import { AxeBuilder } from "@axe-core/playwright";
import type { Page } from "@playwright/test";

/** Which page, in which state and at which width: how a failure is found again. */
export interface Where {
  path: string;
  state: string;
  width: number;
}

/** A violation known and left there for now: one rule, on the elements matching one CSS selector. */
export interface Exception {
  rule: string;
  element: string;
  reason: string;
  /** The issue which tracks it. */
  issue: `https://github.com/${string}/issues/${number}`;
  /** Where it is checked to be there still. */
  seenOn: Where;
}

export const placeOf = ({ path, state, width }: Where) => `${path} (state: ${state}, ${width}px)`;

// axe's tags of WCAG 2.0, 2.1 and 2.2, levels A and AA.
const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22a", "wcag22aa"];

/** The critical and serious violations of the page, one per element. */
async function violationsOf(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(WCAG).analyze();
  return violations
    .filter(({ impact }) => impact === "critical" || impact === "serious")
    .flatMap((violation) =>
      violation.nodes.map((node) => ({ ...violation, ...node, selector: node.target.join(" ") })),
    );
}

type Violation = Awaited<ReturnType<typeof violationsOf>>[number];

async function holds(page: Page, { rule, element }: Exception, violation: Violation) {
  return (
    violation.id === rule &&
    (await page.evaluate(
      ([selector, held]) => document.querySelector(selector)?.matches(held) ?? false,
      [violation.selector, element],
    ))
  );
}

/** Fails on a critical or serious violation no exception holds, saying what to do about each. */
export async function checkAccessibility(page: Page, where: Where, exceptions: Exception[] = []) {
  const found: string[] = [];
  for (const violation of await violationsOf(page)) {
    const held = await Promise.all(exceptions.map((exception) => holds(page, exception, violation)));
    if (!held.includes(true)) {
      found.push(
        [
          `  ${violation.id} (${violation.impact}): ${violation.help}`,
          `    element: ${violation.selector}  ${violation.html}`,
          `    do: ${violation.failureSummary?.replaceAll("\n", "\n      ")}`,
          `    see: ${violation.helpUrl}`,
        ].join("\n"),
      );
    }
  }
  if (found.length > 0) {
    throw new Error(`${placeOf(where)}: ${found.length} accessibility violation(s)\n${found.join("\n")}`);
  }
}

/** Fails when the violation an exception holds is gone: the exception would hide the next one. */
export async function checkException(page: Page, exception: Exception) {
  const violations = await violationsOf(page);
  const held = await Promise.all(violations.map((violation) => holds(page, exception, violation)));
  if (!held.includes(true)) {
    throw new Error(
      `${placeOf(exception.seenOn)}: no ${exception.rule} on ${exception.element} anymore, ` +
        `remove the exception (${exception.issue})`,
    );
  }
}
