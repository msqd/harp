import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { afterEach, expect, test, vi } from "vitest";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

afterEach(() => {
  vi.restoreAllMocks();
});

const star = (request: string) => screen.findByRole("button", { name: `Favourite ${request}` });
const pressed = (button: HTMLElement) => button.getAttribute("aria-pressed") === "true";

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
});

test("puts the star back and says why when the API refuses", async () => {
  server.use(answer("transactions/flag.put", "internal-error"));
  renderApp("/transactions");
  const button = await star("GET /logo.png");

  fireEvent.click(button);

  const message = await screen.findByText("Internal server error.");
  expect(message).toBeDefined();
  expect(screen.getByText("The favourite was not added")).toBeDefined();
  await waitFor(() => expect(pressed(button)).toBe(false));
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

test("opens a row in the current dashboard", async () => {
  const open = vi.spyOn(window, "open").mockReturnValue(null);
  renderApp("/transactions");
  const button = await star("POST /orders");
  const row = button.closest("tr") as HTMLElement;

  fireEvent.click(within(row).getByText("201 Created", { exact: false }));

  expect(open).toHaveBeenCalledWith(`${window.location.origin}/transactions/${list.body.items[0].id}`, "_self");
  expect(row.getAttribute("aria-selected")).toBe("false");
});
