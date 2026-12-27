import { useQuery } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { jsonQueryFn } from "../api/fetchJson";
import { inShell } from "../routes";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

function Broken(): never {
  throw new Error("a message for the developer");
}

const page = (element: React.ReactNode) => inShell([{ path: "broken", element, handle: { title: "Broken page" } }]);
const home = { path: "transactions", element: <p>The transactions</p>, handle: { title: "Transactions" } };

const alert = () => screen.findByRole("alert");

beforeEach(() => {
  vi.stubEnv("DEV", false);
  // React and the router log what a boundary catches.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test("a page which fails is replaced, saying which, and the menu stays", async () => {
  renderApp("/broken", page(<Broken />));

  const failure = within(await alert());
  expect(failure.getByText(/unexpected error stopped this page/)).toBeDefined();
  expect(screen.getByRole("main").contains(await alert())).toBe(true);
  expect(screen.getByRole("heading", { level: 1, name: "Broken page" })).toBeDefined();
  expect(screen.getByRole("navigation")).toBeDefined();
  expect(await screen.findByText("Signed in as jane")).toBeDefined();
});

test("offers to reload the page and to go back home", async () => {
  const reload = vi.fn();
  vi.stubGlobal("location", { ...window.location, origin: window.location.origin, reload });
  renderApp("/broken", page(<Broken />));

  const failure = within(await alert());
  failure.getByRole("button", { name: "Try again" }).click();

  expect(reload).toHaveBeenCalledOnce();
  expect(failure.getByRole("link", { name: "Home" }).getAttribute("href")).toBe(import.meta.env.BASE_URL);
});

test("shows neither the message nor the stack trace outside development", async () => {
  renderApp("/broken", page(<Broken />));
  await alert();

  expect(document.body.textContent).not.toMatch(/a message for the developer|Error:|\bat /);
  expect(screen.queryByRole("region", { name: "Error details" })).toBeNull();
});

test("shows the stack trace in development", async () => {
  vi.stubEnv("DEV", true);
  renderApp("/broken", page(<Broken />));

  const details = await screen.findByRole("region", { name: "Error details" });
  expect(details.textContent).toMatch(/^Error: a message for the developer\n\s+at Broken/);
});

test("going to another page leaves the error", async () => {
  const { router } = renderApp("/broken", inShell([{ path: "broken", element: <Broken /> }, home]));
  await alert();

  await act(() => router.navigate("/transactions"));

  expect(screen.getByText("The transactions")).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a shell which fails is replaced as a whole", async () => {
  // Not something the API answers: it stands for any failure of the shell itself.
  const { client, router } = renderApp("/transactions", inShell([home]));
  await screen.findByText("Signed in as jane");

  act(() => client.setQueryData(["system", "info"], { version: 5 }));

  expect(await alert()).toBeDefined();
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(screen.queryByText("The transactions")).toBeNull();
  expect(router.state.location.pathname).toBe("/transactions");
});

function Listing() {
  const { error } = useQuery({ queryKey: ["listing"], queryFn: jsonQueryFn("/api/transactions") });
  return error ? <p>Could not be listed: {error.message}</p> : <p>Loading</p>;
}

test("a request the API fails is the page's to show, not an error page", async () => {
  server.use(answer("transactions/list", "internal-error"));
  renderApp("/broken", page(<Listing />));

  expect(await screen.findByText("Could not be listed: Internal server error.")).toBeDefined();
  expect(screen.queryByText(/unexpected error/)).toBeNull();
});
