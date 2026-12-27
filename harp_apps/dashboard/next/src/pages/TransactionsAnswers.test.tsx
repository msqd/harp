import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import page2 from "../testing/fixtures/transactions/list/page-2";
import page2Cursor from "../testing/fixtures/transactions/list/page-2-cursor";
import search from "../testing/fixtures/transactions/list/search";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { hold } from "../testing/hold";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  vi.useRealTimers();
});

const pass = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
const rows = () => within(screen.getByRole("grid")).getAllByRole("row").slice(1);
const counted = (count: number) => waitFor(() => expect(rows()).toHaveLength(count));
const busy = () => screen.getByRole("grid").closest("[aria-busy=true]") !== null;
const toPage = (number: string) => fireEvent.click(screen.getAllByRole("button", { name: number })[0]);
const KEPT = "Loading… These rows are the previous ones.";

test("says the rows kept while another page loads are the previous ones, until it answers", async () => {
  renderApp("/transactions");
  await counted(40);
  expect(busy()).toBe(false);
  expect(screen.queryByText(KEPT)).toBeNull();
  const release = hold("transactions/list");

  toPage("2");

  expect((await screen.findByText(KEPT)).closest("[role=status]")).not.toBeNull();
  expect(rows()).toHaveLength(40);
  expect(busy()).toBe(true);

  release();
  await counted(page2Cursor.body.items.length);
  expect(busy()).toBe(false);
  expect(screen.queryByText(KEPT)).toBeNull();
});

test("shows no row of another search once the new one has failed, whatever is asked again", async () => {
  const { router } = renderApp("/transactions");
  await counted(40);
  server.use(answer("transactions/list", "internal-error"));

  await act(() => router.navigate("/transactions?search=nostore"));
  const alert = await screen.findByRole("alert");
  expect(screen.queryByRole("grid")).toBeNull();

  const release = hold("transactions/list");
  await pass(11);
  expect(screen.queryByRole("grid")).toBeNull();
  expect(screen.getByRole("alert")).toBe(alert);
  expect(screen.queryByText(KEPT)).toBeNull();
  release();
});

test.each([
  ["a server error", "/transactions", "internal-error", "Internal server error."],
  ["a refused request", "/transactions?page=nope", "invalid-parameter", "Invalid 'page': expected an integer"],
])("keeps %s as it is until an answer comes", async (_, path, name, message) => {
  server.use(answer("transactions/list", name));
  renderApp(path);
  const alert = await screen.findByRole("alert");

  // Asking again, then failing again.
  const release = hold("transactions/list");
  await pass(11);
  expect(screen.getByRole("alert")).toBe(alert);
  expect(alert.textContent).toContain(message);
  expect(screen.queryByRole("grid")).toBeNull();
  release();
  await pass(1);
  expect(screen.getByRole("alert")).toBe(alert);

  server.use(answer("transactions/list", "success"));
  await pass(10);
  await counted(40);
  expect(screen.queryByRole("alert")).toBeNull();
});

test("does not show the error of a search under another one", async () => {
  const { router } = renderApp("/transactions");
  await counted(40);
  server.use(answer("transactions/list", "internal-error"));
  await act(() => router.navigate("/transactions?search=nostore"));
  await screen.findByRole("alert");
  server.resetHandlers();
  const release = hold("transactions/list");

  await act(() => router.navigate("/transactions?search=zzz"));

  expect(await screen.findByText(KEPT)).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
  release();
});

test("forgets the error of a search once it is answered", async () => {
  server.use(answer("transactions/list", "internal-error"));
  const { router } = renderApp("/transactions?search=nostore");
  await screen.findByRole("alert");
  server.resetHandlers();
  await pass(11);
  await counted(search.body.items.length);
  await act(() => router.navigate("/transactions"));
  await counted(40);

  // Long enough for the answer to leave the cache.
  await pass(6 * 60);
  const release = hold("transactions/list");
  await act(() => router.navigate("/transactions?search=nostore"));

  expect(await screen.findByText(KEPT)).toBeDefined();
  expect(screen.queryByRole("alert")).toBeNull();
  release();
});

test("says a list is empty for the search it is the answer of only", async () => {
  const { router } = renderApp("/transactions?search=zzz");
  expect(await screen.findByText("No transactions match these filters.", { selector: "p" })).toBeDefined();
  const release = hold("transactions/list");

  await act(() => router.navigate("/transactions"));

  expect(busy()).toBe(true);
  expect(screen.queryByText(/^No transactions/)).toBeNull();
  release();
  await counted(40);
});

test("never counts the next pages from kept rows", async () => {
  const { router } = renderApp("/transactions?page=2");
  await counted(page2.body.items.length);
  const release = hold("transactions/list");

  toPage("1");
  await screen.findByText(KEPT);
  toPage("2");

  expect(router.state.location.search).toBe("?page=2");
  release();
  await counted(page2.body.items.length);
});

const oldest = "0".repeat(27);

test.each([
  ["past the last page of a search which finds nothing", "?page=5&search=zzz&method=GET", "?search=zzz&method=GET"],
  ["with a cursor older than every row", `?page=2&cursor=${oldest}&method=GET`, "?method=GET"],
  ["past the last page", "?page=9&method=GET", "?page=2&method=GET"],
])("goes %s to a page which exists, keeping the search and the filters, and Back leaves it", async (_, from, to) => {
  const { router } = renderApp("/transactions?search=nostore");
  await screen.findByRole("grid");

  await act(() => router.navigate(`/transactions${from}`));

  await waitFor(() => expect(router.state.location.search).toBe(to));
  await waitFor(() => expect(busy()).toBe(false));
  expect(screen.queryByText("No transactions yet.")).toBeNull();
  await act(() => router.navigate(-1));
  expect(router.state.location.search).toBe("?search=nostore");
  await pass(1);
  expect(router.state.location.search).toBe("?search=nostore");
});

test("goes to no other page on the word of kept rows", async () => {
  const { router } = renderApp("/transactions?search=zzz");
  await screen.findByText("No transactions match these filters.", { selector: "p" });
  const release = hold("transactions/list");

  await act(() => router.navigate("/transactions?page=2"));
  await pass(1);

  expect(router.state.location.search).toBe("?page=2");
  release();
  await counted(page2.body.items.length);
  expect(router.state.location.search).toBe("?page=2");
});

// Numbers the API reads, and JavaScript does not.
test.each(["٣", "３", "1_0", "\u001c3"])("asks for the page it shows when the address says %j", async (written) => {
  renderApp(`/transactions?page=${encodeURIComponent(written)}`);

  // Page 1, as recorded: the handlers refuse any other request.
  await counted(list.body.items.length);
  expect(screen.getAllByRole("button", { name: "1" })[0].getAttribute("aria-current")).toBe("page");
});
