import { act, fireEvent, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { renderApp } from "../testing/renderApp";
import { Shell } from "./Shell";

const heading = () => screen.findByRole("heading", { level: 1 });
const menu = () => within(screen.getAllByRole("navigation")[0]);
const entry = (name: string) => menu().getByRole("link", { name });
/** What a route change of the client router prevents, and a real navigation leaves to the browser. */
const clientSide = (element: Element) => !fireEvent.click(element);
const current = () =>
  menu()
    .getAllByRole("link")
    .filter((link) => link.getAttribute("aria-current") === "page");

test("lists Overview, Transactions and System, the first and last in the current dashboard", async () => {
  renderApp("/transactions");
  await heading();

  const { origin } = window.location;
  expect(
    menu()
      .getAllByRole("link")
      .map((link) => [link.textContent, link.getAttribute("href")]),
  ).toEqual([
    ["HARP", "/"],
    ["Overview", `${origin}/`],
    ["Transactions", "/transactions"],
    ["System", `${origin}/system`],
  ]);
});

test("announces the current entry, and none on a page that has no entry", async () => {
  const { router } = renderApp("/transactions");
  await heading();

  expect(current()).toEqual([entry("Transactions")]);

  await act(() => router.navigate("/nowhere"));
  expect(current()).toEqual([]);
});

/** Pages to come, shown in the shell. */
const pages = (path: string) => [
  {
    path: "/",
    element: <Shell />,
    children: [{ path, element: <p>A page to come</p>, handle: { title: "A page to come" } }],
  },
];

test("an entry stays current on the pages under its own", async () => {
  renderApp("/transactions/abc", pages("transactions/:id"));
  await heading();

  expect(current()).toEqual([entry("Transactions")]);
});

test("an entry is not current on a page whose name only starts like its own", async () => {
  renderApp("/transactionsfoo", pages("transactionsfoo"));
  await heading();

  expect(current()).toEqual([]);
});

test("marks no entry on an unknown address under one", async () => {
  renderApp("/transactions/abc/def");
  await heading();

  expect(current()).toEqual([]);
});

test.each(["Overview", "System"])("%s leaves to the browser the way to the current dashboard", async (name) => {
  const { router } = renderApp("/transactions");
  await heading();

  expect(clientSide(entry(name))).toBe(false);
  expect(router.state.location.pathname).toBe("/transactions");
});

test.each(["Transactions", "HARP"])("%s changes the route without reloading, keeping the focus", async (name) => {
  const { router } = renderApp("/nowhere");
  await heading();
  const link = entry(name);
  link.focus();

  expect(clientSide(link)).toBe(true);

  await screen.findByRole("heading", { level: 1, name: "Transactions" });
  expect(router.state.location.pathname).toBe("/transactions");
  expect(document.activeElement).toBe(link);
});

test("a followed link which leaves with its page hands the focus to the new content, not to the document", async () => {
  renderApp("/nowhere");
  await heading();
  const link = screen.getByRole("link", { name: "Go to the transactions" });
  link.focus();

  fireEvent.click(link);

  await screen.findByRole("heading", { level: 1, name: "Transactions" });
  const main = screen.getByRole("main");
  expect(main.contains(document.activeElement)).toBe(true);
  expect(document.activeElement).not.toBe(document.body);
});

test("arriving on a page takes the focus nowhere", async () => {
  renderApp("/transactions");
  await heading();

  expect(document.activeElement).toBe(document.body);
});

test.each(["/", "/index.html"])("arriving through %s takes the focus nowhere", async (path) => {
  const { router } = renderApp(path);
  await heading();

  expect(router.state.location.pathname).toBe("/transactions");
  expect(document.activeElement).toBe(document.body);
});
