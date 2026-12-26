import { screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import { TransactionsPage } from "../pages/TransactionsPage";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";
import { Shell } from "./Shell";

const instance = () => within(screen.getByRole("group", { name: "This instance" }));
const signedIn = () => screen.findByText("Signed in as jane");
const help = () => instance().getByRole("link", { name: "Help" });

test("says who is signed in and which version runs", async () => {
  renderApp("/transactions");

  expect((await signedIn()).textContent).toBe("Signed in as jane");
  const version = instance().getByText("v1.2.3");
  expect(version.textContent).toBe("Version v1.2.3");
  expect(version.getAttribute("title")).toBe("abcdef0");
});

test("says so when nobody is signed in", async () => {
  server.use(answer("system/info", "anonymous"));
  renderApp("/transactions");

  expect(await screen.findByText("Not signed in")).toBeDefined();
});

test("shows the message of the API when it cannot tell, and keeps the help", async () => {
  server.use(answer("system/info", "internal-error"));
  renderApp("/transactions");

  expect((await screen.findByRole("alert")).textContent).toBe("Internal server error.");
  expect(help().getAttribute("href")).toContain("/en/latest/user/");
});

test("Help opens the documentation of the running version, in another tab", async () => {
  renderApp("/transactions");
  await signedIn();

  expect(help().getAttribute("href")).toBe(
    "https://docs.harp-project.net/en/1.2/user/?utm_source=dashboard&utm_medium=help",
  );
  expect(help().getAttribute("target")).toBe("_blank");
  expect(help().getAttribute("rel")).toBe("noreferrer");
});

const toCurrent = () => screen.queryByRole("link", { name: "Open in the current dashboard" });

test("links the same view in the current dashboard", async () => {
  renderApp("/transactions");
  await signedIn();

  expect(toCurrent()?.getAttribute("href")).toBe(`${window.location.origin}/transactions`);
});

test("has no such link for a page which does not exist", async () => {
  renderApp("/nowhere");
  await signedIn();

  expect(toCurrent()).toBeNull();
});

test("a page to come only declares its route, its title and its view in the current dashboard", async () => {
  const page = { title: "A transaction", currentDashboard: "/transactions/:id" };
  renderApp("/transactions/abc", [
    {
      path: "/",
      element: <Shell />,
      children: [{ path: "transactions/:id", element: <TransactionsPage />, handle: page }],
    },
  ]);
  await signedIn();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("A transaction");
  expect(toCurrent()?.getAttribute("href")).toBe(`${window.location.origin}/transactions/abc`);
});
