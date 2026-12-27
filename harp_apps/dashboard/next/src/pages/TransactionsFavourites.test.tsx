import { focusManager, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { delay, HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import failure from "../testing/fixtures/transactions/flag.put/internal-error";
import accepted from "../testing/fixtures/transactions/flag.put/success";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { hold } from "../testing/hold";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

afterEach(() => {
  vi.restoreAllMocks();
  focusManager.setFocused(undefined);
  onlineManager.setOnline(true);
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

/**
 * An API which stores the favourite of GET /logo.png, and answers its changes in order with `statuses`. From `hold` to
 * `release`, a list is read when it is asked for and answered later.
 */
function storing(statuses: number[] = []) {
  const state = { stored: false, out: 0, most: 0, hold, release: () => {} };
  let held: Promise<void> | undefined;
  function hold() {
    held = new Promise((resolve) => {
      state.release = resolve;
    });
  }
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
    http.get("/api/transactions", async () => {
      const flags = state.stored ? ["favorite"] : [];
      await held;
      return HttpResponse.json({
        ...list.body,
        items: list.body.items.map((item) =>
          item.id.startsWith(logo) ? { ...item, extras: { ...item.extras, flags } } : item,
        ),
      });
    }),
  );
  return state;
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
  const api = storing();
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  api.hold();
  const sent = requests();
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  await waitFor(() => expect(sent()).toHaveLength(1));

  fireEvent.click(button);
  await waitFor(() => expect(api.stored).toBe(true));
  await settled();
  expect(pressed(button)).toBe(true);
  api.release();
  await settled();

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

test("shows the change on kept rows, then on the list they were kept for", async () => {
  const api = storing();
  const { router } = renderApp("/transactions");
  const button = await star("GET /logo.png");
  api.hold();
  await act(() => router.navigate("/transactions?search=logo"));

  fireEvent.click(button);
  await waitFor(() => expect(api.stored).toBe(true));
  await settled();
  expect(pressed(button)).toBe(true);
  api.release();

  await waitFor(() => expect(screen.getByRole("grid").closest("[aria-busy=true]")).toBeNull());
  expect(pressed(await star("GET /logo.png"))).toBe(true);
});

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

test("sends the second of two quick clicks without waiting for a list on its way", async () => {
  const api = storing();
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  api.hold();
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  const sent = requests();

  fireEvent.click(button);
  await waitFor(() => expect(pressed(button)).toBe(true));
  fireEvent.click(button);

  const changes = () => sent().filter((request) => !request.startsWith("GET"));
  await waitFor(() => expect(changes()).toHaveLength(2));
  await act(() => delay(200));
  expect(api.stored).toBe(false);
  expect(pressed(button)).toBe(false);
  api.release();
});

test("the last of two quick clicks wins while both are out", async () => {
  renderApp("/transactions");
  const button = await star("GET /logo.png");
  const accept = hold("transactions/flag.put");

  fireEvent.click(button);
  await waitFor(() => expect(pressed(button)).toBe(true));
  fireEvent.click(button);
  await settled();

  expect(pressed(button)).toBe(false);
  accept();
  await settled();
});

test.each(["before that page is asked for", "while it is on its way", "once it has answered"])(
  "a star clicked on kept rows shows on another page, when it is accepted %s",
  async (when) => {
    const api = storing();
    const { router } = renderApp("/transactions");
    const button = await star("GET /logo.png");
    api.hold();
    await act(() => router.navigate("/transactions?search=kept"));
    const release = hold("transactions/flag.put");
    const accept = async () => {
      release();
      await waitFor(() => expect(api.stored).toBe(true));
      await settled();
    };
    const loaded = () => waitFor(() => expect(screen.getByRole("grid").closest("[aria-busy=true]")).toBeNull());
    fireEvent.click(button);
    await waitFor(() => expect(pressed(button)).toBe(true));

    if (when === "before that page is asked for") {
      await accept();
    }
    await act(() => router.navigate("/transactions?search=logo"));
    await settled();
    if (when === "while it is on its way") {
      await accept();
    }
    expect(pressed(await star("GET /logo.png"))).toBe(true);
    api.release();
    await loaded();
    if (when === "once it has answered") {
      await accept();
    }

    expect(pressed(await star("GET /logo.png"))).toBe(true);
  },
);

/** What cuts the list off while a request is being retried, and brings it back. */
const away = {
  "tab hidden": (gone: boolean) => focusManager.setFocused(gone ? false : undefined),
  "network lost": (gone: boolean) => onlineManager.setOnline(!gone),
};

test.each(["tab hidden", "network lost"] as const)(
  "the list updates again after quick clicks, then the %s and back",
  async (what) => {
    const api = storing();
    const { client, router } = renderApp("/nowhere");
    client.setDefaultOptions({ queries: { retry: 3, retryDelay: 150 } });
    await act(() => router.navigate("/transactions"));
    const button = await star("GET /logo.png");
    // The list fails until its reader is back.
    let down = true;
    server.use(http.get("/api/transactions", () => (down ? HttpResponse.error() : undefined)));
    const sent = requests();
    const lists = () => sent().filter((request) => request.startsWith("GET")).length;
    fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
    await waitFor(() => expect(lists()).toBe(1));

    fireEvent.click(button);
    await waitFor(() => expect(pressed(button)).toBe(true));
    fireEvent.click(button);
    await waitFor(() => expect(pressed(button)).toBe(false));
    act(() => away[what](true));
    await act(() => delay(600));
    down = false;
    const before = lists();
    act(() => away[what](false));

    await waitFor(() => expect(lists()).toBeGreaterThan(before));
    await waitFor(() => expect(client.isFetching()).toBe(0));
    expect(client.isMutating()).toBe(0);
    expect(pressed(button)).toBe(api.stored);
  },
);

test.each(["updating", "loading"])(
  "shows what is stored after a refusal, not what a list still %s had read",
  async (what) => {
    const api = storing([500]);
    const { router } = renderApp("/transactions");
    const button = await star("GET /logo.png");
    api.hold();
    const sent = requests();
    if (what === "updating") {
      fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
    } else {
      await act(() => router.navigate("/transactions?search=logo"));
    }
    await waitFor(() => expect(sent()).toHaveLength(1));
    await settled();
    // Stored, then failed.
    api.stored = true;

    fireEvent.click(button);
    await screen.findByText("The favourite was not added");
    api.release();
    await waitFor(() => expect(screen.getByRole("grid").closest("[aria-busy=true]")).toBeNull());
    await settled();

    expect(pressed(await star("GET /logo.png"))).toBe(true);
    expect(sent().filter((request) => request.startsWith("GET"))).toHaveLength(2);
  },
);

test("changes two transactions at once", async () => {
  const api = storing();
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
