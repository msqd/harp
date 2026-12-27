import { expect, type Page } from "@playwright/test";
import type { Case } from "./api";

export interface State {
  name: string;
  /** Recorded cases answered instead of the dataset's. */
  cases?: Case[];
  /** The widths it exists at, when not all. */
  widths?: number[];
  /** What the reader does to get there, and the wait for it to show. */
  open?: (page: Page) => Promise<void>;
}

/** The page once its data is there. */
export const loaded: State = { name: "loaded" };

export const phoneMenu: State = {
  name: "menu open",
  widths: [390, 320],
  open: async (page) => {
    await page.getByRole("button", { name: "Open main menu" }).click();
    await expect(page.getByRole("navigation").getByRole("link", { name: "Transactions" })).toBeVisible();
  },
};

export const developmentSettings: State = {
  name: "development settings dialog",
  open: async (page) => {
    await page.getByRole("button", { name: /development-only setting/ }).click();
    // by its title: the element with the role has no size of its own
    await expect(page.getByRole("heading", { name: "Development-only settings in use" })).toBeVisible();
  },
};

export const instanceUnreachable: State = {
  name: "/api/system failing",
  cases: [["system/info", "internal-error"]],
  // the shell's alert: a page may have its own
  open: async (page) =>
    await expect(page.getByRole("group", { name: "This instance" }).getByRole("alert")).toBeVisible(),
};

/** The page as one recorded case of the API leaves it. */
export const recordedAs = (name: string, ...cases: Case[]): State => ({ name, cases });

/** What the shell can show, checked on every page. */
export const everyPage = [loaded, phoneMenu, developmentSettings, instanceUnreachable];
