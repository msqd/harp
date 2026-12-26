import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { renderApp } from "./testing/renderApp";

const heading = () => screen.findByRole("heading", { level: 1 });

test.each(["/", "/index.html", "/transactions"])("%s shows the transactions", async (path) => {
  const { router } = renderApp(path);

  expect((await heading()).textContent).toBe("Transactions");
  expect(router.state.location.pathname).toBe("/transactions");
  expect(within(screen.getByRole("main")).getByText(/current dashboard lists them/)).toBeDefined();
});

test.each(["/", "/index.html"])("going back from %s does not bounce on the redirection", async (path) => {
  const { router } = renderApp(path);

  await heading();

  expect(router.state.historyAction).toBe("REPLACE");
});

test.each(["/nowhere", "/transactions/abc/def", "/system"])("%s is a 404 page, in the layout", async (path) => {
  const { router } = renderApp(path);

  expect((await heading()).textContent).toBe("Page not found");
  expect(screen.getByRole("navigation")).toBeDefined();
  expect(router.state.location.pathname).toBe(path);
  const main = screen.getByRole("main");
  expect(within(main).getByText(/does not exist/)).toBeDefined();
  expect(within(main).getByRole("link", { name: "Go to the transactions" }).getAttribute("href")).toBe("/transactions");
});

test.each([
  ["/transactions", "Transactions · HARP Dashboard"],
  ["/nowhere", "Page not found · HARP Dashboard"],
])("%s gives the document its title", async (path, title) => {
  renderApp(path);

  await heading();

  expect(document.title).toBe(title);
});
