/**
 * What `pages.spec.ts` needs beyond the route table: `src/routes.tsx` alone says which pages exist. Every page is
 * checked loaded and with what the shell shows (menu, dialog, API failing).
 *
 * An address for a route with a parameter, and the states of a page, one per line:
 *
 *   "/things/:id": { example: "/things/42", states: [recordedAs("no thing", ["things/detail", "not-found"])] },
 */
import { expect, type Page } from "@playwright/test";
import type { Exception } from "./harness/accessibility";
import type { Declaration } from "./harness/pages";
import { recordedAs, type State } from "./harness/states";

/** The filters, there at once beside the list and opened by the reader on a phone. */
async function openFilters(page: Page) {
  const toggle = page.getByRole("button", { name: /^Filters/ });
  if ((await toggle.getAttribute("aria-expanded")) === "false") {
    await toggle.click();
  }
  await expect(page.getByRole("region", { name: "Filters" })).toBeVisible();
}

const filters: State[] = [
  { name: "filters open", widths: [390, 320], open: openFilters },
  {
    name: "active filters",
    open: async (page) => {
      await openFilters(page);
      await page.getByRole("region", { name: "Filters" }).locator("label", { hasText: "POST" }).click();
      await expect(page.getByRole("button", { name: "Filters (1 active)" })).toBeVisible();
    },
  },
  {
    name: "custom period",
    open: async (page) => {
      await openFilters(page);
      await page.getByRole("button", { name: "Custom", exact: true }).click();
      await expect(page.getByLabel("Start date and time")).toBeVisible();
    },
  },
  {
    name: "failed filters",
    cases: [["transactions/filters", "internal-error"]],
    open: async (page) => {
      await openFilters(page);
      const alert = page.getByRole("region", { name: "Filters" }).getByRole("alert");
      await expect(async () => {
        await page.clock.runFor(5_000); // past one retry, the next being planned once it is answered
        await expect(alert).toBeVisible({ timeout: 200 });
      }).toPass();
    },
  },
  {
    name: "hostile tags",
    cases: [
      ["transactions/list", "hostile"],
      ["transactions/filters", "hostile"],
    ],
    open: openFilters,
  },
];

export const pages: Record<string, Declaration> = {
  "/transactions": {
    states: [
      recordedAs("not signed in", ["system/info", "anonymous"]),
      recordedAs("failed list", ["transactions/list", "internal-error"]),
      recordedAs("no transactions", ["transactions/list", "empty"]),
      recordedAs("refused filter", ["transactions/list", "invalid-tag"]),
      ...filters,
    ],
  },
  "/*": { example: "/nowhere" },
};

/** Violations left there for now, each with its issue. Fix rather than add to it. */
export const exceptions: Exception[] = [];
