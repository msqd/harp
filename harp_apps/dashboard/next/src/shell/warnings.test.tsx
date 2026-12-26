import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

async function show(state: string) {
  if (state !== "success") {
    server.use(answer("system/info", state));
  }
  renderApp("/transactions");
  await screen.findByText(/^v/, { selector: "[title]" });
}

/** The badge as a screen reader reads it: its text, none of it hidden. */
const badge = () => screen.queryByText(/New version/)?.parentElement ?? null;
const releaseNotes = () => screen.queryByRole("link", { name: "Release notes" });

test.each([
  ["success", "New version available: 1.2.4, 2.0.0. Release notes"],
  ["patch-only", "New version available: 1.2.4. Release notes"],
  ["release-only", "New version available: 2.0.0. Release notes"],
])("offers the newer versions of %s, with the release notes", async (state, text) => {
  await show(state);

  expect(badge()?.textContent).toBe(text);
  expect(releaseNotes()?.getAttribute("href")).toBe("https://docs.harp-project.net/en/stable/changelogs/index.html");
  expect(releaseNotes()?.getAttribute("target")).toBe("_blank");
});

test.each(["up-to-date", "never-checked", "update-disabled"])("offers nothing when %s", async (state) => {
  await show(state);

  expect(badge()).toBeNull();
  expect(releaseNotes()).toBeNull();
});

const warning = () => screen.queryByRole("button", { name: /development-only/ });

test.each([
  ["success", "1 development-only setting"],
  ["anonymous", "2 development-only settings"],
])("warns of the development-only settings of %s", async (state, name) => {
  await show(state);

  expect(warning()?.textContent).toBe(name);
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("warns of nothing in production", async () => {
  await show("production");

  expect(warning()).toBeNull();
});

test("lists each development-only setting, what to use instead and the documentation, until closed", async () => {
  await show("anonymous");
  const button = warning() as HTMLElement;
  button.focus();

  fireEvent.click(button);

  const dialog = within(await screen.findByRole("dialog", { name: "Development-only settings in use" }));
  expect(dialog.getByText("storage.url")).toBeDefined();
  expect(dialog.getByText(/use PostgreSQL in production/)).toBeDefined();
  expect(dialog.getByText("dashboard.auth.type")).toBeDefined();
  expect(dialog.getByText(/Use dashboard.auth.type=basic/)).toBeDefined();
  expect(dialog.getByRole("link", { name: /going to production/i }).getAttribute("href")).toContain("/en/1.2/user/");

  fireEvent.keyDown(document.activeElement as Element, { key: "Escape" });

  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(button));
});
