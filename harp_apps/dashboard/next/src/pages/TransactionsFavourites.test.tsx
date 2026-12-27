import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import failure from "../testing/fixtures/transactions/flag.put/internal-error";
import accepted from "../testing/fixtures/transactions/flag.put/success";
import search from "../testing/fixtures/transactions/list/search";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { hold } from "../testing/hold";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

afterEach(() => {
  vi.restoreAllMocks();
});

const star = (request: string) => screen.findByRole("button", { name: `Favourite ${request}` });
const pressed = (button: HTMLElement) => button.getAttribute("aria-pressed") === "true";

/** Long enough for what a change does once it is answered. */
const settled = () => act(() => new Promise((resolve) => setTimeout(resolve, 50)));

/** The requests sent from now on, as `METHOD url`. */
function requests() {
  const spy = vi.spyOn(globalThis, "fetch");
  return () => spy.mock.calls.map(([url, init]) => `${init?.method ?? "GET"} ${url}`);
}

test.each([
  ["adds", "GET /logo.png", "PUT", "txBinary", false],
  ["removes", "POST /orders", "DELETE", "txSuccess", true],
])("%s a favourite, without asking for the list again", async (_, request, method, id, before) => {
  renderApp("/transactions");
  const button = await star(request);
  expect(pressed(button)).toBe(before);
  const sent = requests();

  fireEvent.click(button);

  await waitFor(() => expect(pressed(button)).toBe(!before));
  const item = list.body.items.find((transaction) => transaction.id.startsWith(id));
  await waitFor(() => expect(sent()).toEqual([`${method} /api/transactions/${item?.id}/flags/favorite`]));
  // The change has ended: what was accepted stays, and nothing was asked again.
  await settled();
  expect(pressed(button)).toBe(!before);
  expect(sent()).toHaveLength(1);
});

test.each([
  ["added", "GET /logo.png", "transactions/flag.put", false],
  ["removed", "POST /orders", "transactions/flag.delete", true],
] as const)("puts the star back and says it was not %s when the API refuses", async (what, request, route, before) => {
  server.use(answer(route, "internal-error"));
  renderApp("/transactions");
  const button = await star(request);

  fireEvent.click(button);

  const message = await screen.findByText("Internal server error.");
  expect(message).toBeDefined();
  expect(screen.getByText(`The favourite was not ${what}`)).toBeDefined();
  await waitFor(() => expect(pressed(button)).toBe(before));
});

test("is not undone by an update which was on its way", async () => {
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let answered = false;
  server.use(
    http.get("/api/transactions", async () => {
      await held;
      answered = true;
      return HttpResponse.json(list.body);
    }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));

  fireEvent.click(button);
  await waitFor(() => expect(pressed(button)).toBe(true));
  release();
  await waitFor(() => expect(answered).toBe(true));
  await new Promise((resolve) => setTimeout(resolve, 50));

  expect(pressed(button)).toBe(true);
});

test("is not undone by an update asked for before it was accepted", async () => {
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  const accept = hold("transactions/flag.put");

  fireEvent.click(button);
  await waitFor(() => expect(pressed(button)).toBe(true));
  const sent = requests();
  // Answers without the change, as recorded.
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  await waitFor(() => expect(sent()).toHaveLength(1));
  await settled();
  expect(pressed(button)).toBe(true);
  accept();
  await settled();

  expect(pressed(button)).toBe(true);
});

test("does not cancel a list still loading, which then shows the change", async () => {
  server.use(answer("transactions/flag.put", "success"));
  const { router } = renderApp("/transactions");
  const name = "GET /orders/nostore";
  const button = await star(name);
  const release = hold("transactions/list");
  await act(() => router.navigate("/transactions?search=nostore"));

  fireEvent.click(button);
  await waitFor(() => expect(pressed(button)).toBe(true));
  await settled();
  // Answers without the change, as recorded.
  release();

  await waitFor(() => expect(screen.getAllByRole("button", { name: /^Favourite/ })).toHaveLength(search.body.total));
  await settled();
  expect(pressed(await star(name))).toBe(true);
});

/** An API which stores the favourite of GET /logo.png, and answers its changes in order with `statuses`. */
function storing(statuses: number[]) {
  const state = { stored: false, out: 0, most: 0 };
  const logo = "txBinary";
  const change = async (request: Request) => {
    state.out += 1;
    state.most = Math.max(state.most, state.out);
    await delay(100);
    state.out -= 1;
    const status = statuses.shift() ?? 200;
    if (status !== 200) {
      return HttpResponse.json(failure.body, { status });
    }
    state.stored = request.method === "PUT";
    return HttpResponse.json(accepted.body);
  };
  server.use(
    http.put("/api/transactions/:id/flags/favorite", ({ request }) => change(request)),
    http.delete("/api/transactions/:id/flags/favorite", ({ request }) => change(request)),
    http.get("/api/transactions", () =>
      HttpResponse.json({
        ...list.body,
        items: list.body.items.map((item) =>
          item.id.startsWith(logo)
            ? { ...item, extras: { ...item.extras, flags: state.stored ? ["favorite"] : [] } }
            : item,
        ),
      }),
    ),
  );
  return state;
}

test.each([
  ["both fail", [500, 500], 2],
  ["the first one fails", [500, 200], 2],
  ["the last one fails", [200, 500], 2],
  ["none fails", [200, 200], 2],
  ["the last of three fails", [200, 200, 500], 3],
])("ends on what is stored after quick clicks, sent one at a time, when %s", async (_, statuses, clicks) => {
  const api = storing(statuses);
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  const sent = requests();

  for (let click = 0; click < clicks; click += 1) {
    fireEvent.click(button);
    await waitFor(() => expect(pressed(button)).toBe(click % 2 === 0));
  }

  const changes = () => sent().filter((request) => !request.startsWith("GET"));
  await waitFor(() => expect(changes()).toHaveLength(clicks));
  await act(() => delay(400));
  expect(api.most).toBe(1);
  expect(pressed(button)).toBe(api.stored);
});

test("shows what is stored after a change the API stored and then failed", async () => {
  const api = storing([500]);
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  api.stored = true;

  fireEvent.click(button);

  await screen.findByText("The favourite was not added");
  await waitFor(() => expect(pressed(button)).toBe(true));
  await settled();
  expect(pressed(button)).toBe(true);
});

test("changes two transactions at once", async () => {
  const api = storing([]);
  renderApp("/transactions");
  const buttons = [await star("GET /logo.png"), await star("POST /orders")];

  for (const button of buttons) {
    fireEvent.click(button);
  }

  await waitFor(() => expect(api.most).toBe(2));
  await act(() => delay(400));
});

test.each(["added", "refused"])("a favourite %s hides neither a failed update nor its time", async (what) => {
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  server.use(answer("transactions/list", "internal-error"));
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  const alert = await screen.findByRole("alert");
  // The time of the list has a second for unit.
  await act(() => delay(1100));
  const sentence = alert.textContent;
  if (what === "refused") {
    server.use(answer("transactions/flag.put", "internal-error"));
  }
  const sent = requests();

  fireEvent.click(button);
  await waitFor(() => expect(sent()).not.toEqual([]));
  await settled();

  expect(pressed(button)).toBe(what === "added");
  expect(alert.isConnected).toBe(true);
  expect(alert.textContent).toBe(sentence);
});

test("opens a row in the current dashboard", async () => {
  const open = vi.spyOn(window, "open").mockReturnValue(null);
  renderApp("/transactions");
  const button = await star("POST /orders");
  const row = button.closest("tr") as HTMLElement;

  fireEvent.click(within(row).getByText("201 Created", { exact: false }));

  expect(open).toHaveBeenCalledWith(`${window.location.origin}/transactions/${list.body.items[0].id}`, "_self");
  expect(row.getAttribute("aria-selected")).toBe("false");
});
