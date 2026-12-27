import { focusManager, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, type MockInstance, test, vi } from "vitest";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

let fetched: MockInstance<typeof fetch>;

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fetched = vi.spyOn(globalThis, "fetch");
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  focusManager.setFocused(undefined);
  onlineManager.setOnline(true);
});

/** How many times the list was asked for. */
const asked = () => fetched.mock.calls.filter(([url]) => String(url).startsWith("/api/transactions")).length;
const pass = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const busy = () => screen.getByRole("grid").getAttribute("aria-busy") === "true";
const rows = () => within(screen.getByRole("grid")).getAllByRole("row").slice(1);

async function open() {
  const view = renderApp("/transactions");
  await waitFor(() => expect(rows()).toHaveLength(40));
  return view;
}

test("asks again every 10 s, keeping the rows, the focus and the table as it is", async () => {
  await open();
  const row = rows()[3];
  row.focus();

  await pass(9);
  expect(asked()).toBe(1);
  await pass(2);

  expect(asked()).toBe(2);
  expect(busy()).toBe(false);
  expect(rows()[3]).toBe(row);
  expect(document.activeElement).toBe(row);
});

test("asks nothing while the tab is hidden, as the current dashboard", async () => {
  await open();

  act(() => focusManager.setFocused(false));
  await pass(35);

  expect(asked()).toBe(1);
});

test("pauses: no update on time nor on coming back to the window, until resumed", async () => {
  await open();

  click("Pause live updates");
  expect(screen.getByText("Live updates paused")).toBeDefined();
  await pass(35);
  act(() => focusManager.setFocused(false));
  act(() => focusManager.setFocused(true));
  await pass(1);
  expect(asked()).toBe(1);

  click("Resume live updates");
  await pass(1);
  expect(asked()).toBe(2);
  expect(screen.queryByText("Live updates paused")).toBeNull();
  await pass(10);
  expect(asked()).toBe(3);
});

/** Leaves and comes back: the tab by its focus, the network by its connection. */
const back = {
  tab: () => {
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
  },
  network: () => {
    act(() => onlineManager.setOnline(false));
    act(() => onlineManager.setOnline(true));
  },
};

test.each(["tab", "network"] as const)("asks at once when the %s is back, unless paused", async (what) => {
  await open();

  back[what]();
  await pass(1);
  expect(asked()).toBe(2);

  click("Pause live updates");
  back[what]();
  await pass(1);
  expect(asked()).toBe(2);
});

test("refreshes by hand, paused or not", async () => {
  await open();
  click("Pause live updates");

  click("Refresh transactions");
  await pass(1);

  expect(asked()).toBe(2);
});

test("starts live again when the list is opened anew", async () => {
  const { router } = await open();
  click("Pause live updates");

  await act(() => router.navigate("/nowhere"));
  await act(() => router.navigate("/transactions"));

  expect(await screen.findByRole("button", { name: "Pause live updates" })).toBeDefined();
});

test("keeps the list when a refresh fails and says so, until one succeeds", async () => {
  await open();
  server.use(answer("transactions/list", "internal-error"));

  await pass(11);

  const alert = await screen.findByRole("alert");
  expect(alert.textContent).toMatch(/^The last update failed: Internal server error\. The list is the one of \d/);
  expect(rows()).toHaveLength(40);

  server.resetHandlers();
  await pass(10);

  await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
});
