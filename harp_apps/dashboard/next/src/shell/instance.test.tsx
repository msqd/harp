import { act, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { expect, test } from "vitest";
import { TransactionsPage } from "../pages/TransactionsPage";
import success from "../testing/fixtures/system/info/success";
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

const FAILURE = "The instance's information could not be loaded: Internal server error.";

test("says what failed, with the message of the API, and keeps the help", async () => {
  server.use(answer("system/info", "internal-error"));
  renderApp("/transactions");

  expect((await screen.findByRole("alert")).textContent).toBe(FAILURE);
  expect(help().getAttribute("href")).toContain("/en/latest/user/");
});

test("says a refresh failed, next to what was loaded", async () => {
  const { client } = renderApp("/transactions");
  await signedIn();
  expect(screen.queryByRole("alert")).toBeNull();

  server.use(answer("system/info", "internal-error"));
  await act(() => client.refetchQueries());

  expect((await screen.findByRole("alert")).textContent).toBe(FAILURE);
  expect(instance().getByText("Signed in as jane")).toBeDefined();
  expect(instance().getByText("v1.2.3")).toBeDefined();
});

test("no longer says a refresh failed once the next one succeeds", async () => {
  server.use(answer("system/info", "internal-error"));
  const { client } = renderApp("/transactions");
  await screen.findByRole("alert");

  server.resetHandlers();
  await act(() => client.refetchQueries());

  await signedIn();
  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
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

test("a page with child routes keeps its title and its view in the current dashboard", async () => {
  const page = { title: "Transactions", currentDashboard: "/transactions" };
  renderApp("/transactions/abc", [
    {
      path: "/",
      element: <Shell />,
      children: [{ path: "transactions", handle: page, children: [{ path: ":id", element: <p>One of them</p> }] }],
    },
  ]);
  await signedIn();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transactions");
  expect(document.title).toBe("Transactions · HARP Dashboard");
  expect(toCurrent()?.getAttribute("href")).toBe(`${window.location.origin}/transactions`);
});

test("a child route which says something about itself wins over its parent", async () => {
  const parent = { title: "Transactions", currentDashboard: "/transactions" };
  const child = { title: "A transaction", currentDashboard: "/transactions/:id" };
  renderApp("/transactions/abc", [
    {
      path: "/",
      element: <Shell />,
      children: [
        { path: "transactions", handle: parent, children: [{ path: ":id", element: <p>One</p>, handle: child }] },
      ],
    },
  ]);
  await signedIn();

  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("A transaction");
  expect(document.title).toBe("A transaction · HARP Dashboard");
  expect(toCurrent()?.getAttribute("href")).toBe(`${window.location.origin}/transactions/abc`);
});

const { update, development_only_settings, ...rest } = success.body;

// Built from a recorded answer: the API of this version always sends both.
test.each([
  ["without update", { ...rest, development_only_settings }],
  ["with update null", { ...success.body, update: null }],
  ["without development_only_settings", { ...rest, update }],
  ["with development_only_settings null", { ...success.body, development_only_settings: null }],
])("shows what it has of an instance answering %s", async (_, body) => {
  server.use(http.get("/api/system", () => HttpResponse.json(body)));
  renderApp("/transactions");

  await signedIn();

  expect(instance().getByText("v1.2.3")).toBeDefined();
  expect(screen.getAllByRole("navigation")[0]).toBeDefined();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Transactions");
});
