import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { expect, test } from "vitest";
import page2 from "../testing/fixtures/transactions/list/page-2";
import page2Cursor from "../testing/fixtures/transactions/list/page-2-cursor";
import search from "../testing/fixtures/transactions/list/search";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

/** The table, once the API has answered. */
async function table() {
  const grid = await screen.findByRole("grid");
  await waitFor(() => expect(grid.getAttribute("aria-busy")).not.toBe("true"));
  return grid;
}
/** The data rows, the one of the column titles left aside. */
const rows = async () =>
  within(await table())
    .getAllByRole("row")
    .slice(1);
test("lists the transactions the API answers, newest first", async () => {
  renderApp("/transactions");

  expect(await rows()).toHaveLength(list.body.items.length);
  const [first] = await rows();
  expect(first.textContent).toContain("POST");
  expect(first.textContent).toContain("orders");
  expect(first.textContent).toContain("/orders");
  expect(first.textContent).toContain("201 Created");
  expect(first.textContent?.replace(/\s/g, " ")).toContain("125 ms");
});

const text = (element: Element) => element.textContent?.replace(/\s+/g, " ") ?? "";
/** The row of one recorded transaction: the order of the list is the order of the answer. */
const rowOf = async (id: string) => (await rows())[list.body.items.findIndex((item) => item.id.startsWith(id))];

test.each([
  ["txSkipRequest", "Request not stored"],
  ["txSkipResponse", "/orders/skipresponse · Response not stored"],
  ["txShedMessages", "Messages shed under load"],
  ["txNetworkError", "/?q=down · Unavailable"],
  ["txOverBudget", "Request body over memory budget"],
  ["txNoEndpoint", "No request recorded"],
])("says in the row of %s why it has less to show: %s", async (id, why) => {
  renderApp("/transactions");

  expect(text(await rowOf(id))).toContain(why);
});

test.each([
  "txSuccess",
  "txSkipBodies",
  "txShedBodies",
  "txTruncated",
  "txClientGone",
  "txUpstreamGone",
  "txAbandoned",
])("has nothing to explain in the row of %s", async (id) => {
  renderApp("/transactions");

  expect(text(await rowOf(id))).not.toMatch(/not stored|under load|recorded|·|n\/a/i);
});

test("says which message was shed under load when the other one is stored", async () => {
  server.use(answer("transactions/list", "shed-apart"));
  renderApp("/transactions");

  const [response, request] = await rows();

  expect(text(response)).toContain("/orders · Response shed under load");
  expect(text(request)).toContain("Request shed under load");
  expect(text(request)).toContain("200 OK");
});

test("reads an abandoned transaction as abandoned", async () => {
  renderApp("/transactions");

  expect(within(await rowOf("txAbandoned")).getByText("Abandoned")).toBeDefined();
});

test.each([
  ["txCached", "Cache HIT"],
  ["txBinary", "Cache BYPASS"],
])("says in the row of %s what the cache did: %s", async (id, what) => {
  renderApp("/transactions");

  expect(within(await rowOf(id)).getByRole("img", { name: new RegExp(what) })).toBeDefined();
});

test("states above the list how many transactions are in progress", async () => {
  renderApp("/transactions");
  const grid = await table();

  const banner = screen.getByText("1 transaction in progress, listed once it ends.");

  expect(banner.compareDocumentPosition(grid) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("says an instance without traffic has no transaction yet, without a banner", async () => {
  server.use(answer("transactions/list", "empty"));
  renderApp("/transactions");
  await table();

  expect(screen.getByText("No transactions yet.", { selector: "td *, td" })).toBeDefined();
  expect(screen.queryByText(/in progress/)).toBeNull();
});

test("says a search finds nothing", async () => {
  renderApp("/transactions?search=zzz");
  await table();

  expect(screen.getByText("No transactions match these filters.", { selector: "p" })).toBeDefined();
});

test.each([
  ["/transactions?page=nope", "invalid-parameter", "Invalid 'page': expected an integer"],
  ["/transactions", "internal-error", "Internal server error."],
])("shows at %s the message of the API, and no empty list", async (path, name, message) => {
  if (name === "internal-error") {
    server.use(answer("transactions/list", name));
  }
  renderApp(path);

  expect((await screen.findByRole("alert")).textContent).toContain(message);
  expect(screen.queryByRole("grid")).toBeNull();
  expect(screen.getByRole("link", { name: "Back to the first page" }).getAttribute("href")).toBe("/transactions");
});

const newest = list.body.items[0].id;
const counted = async (count: number) => waitFor(async () => expect(await rows()).toHaveLength(count));
/** The list has a paginator above and one under it. */
const toPage = (number: string) => fireEvent.click(screen.getAllByRole("button", { name: number })[0]);

test("goes to a page in one history entry, counting from the newest transaction of page 1", async () => {
  const { router } = renderApp("/transactions");
  await counted(40);

  toPage("2");

  // Page 2 as recorded with that cursor: the handlers refuse any other request.
  await counted(page2Cursor.body.items.length);
  expect(router.state.location.search).toBe(`?page=2&cursor=${newest}`);
  expect(router.state.historyAction).toBe("PUSH");

  await act(() => router.navigate(-1));
  await counted(40);
  expect(router.state.location.search).toBe("");
});

test("drops the cursor on the way back to page 1", async () => {
  const { router } = renderApp(`/transactions?page=2&cursor=${newest}`);
  await counted(page2Cursor.body.items.length);

  toPage("1");

  await counted(40);
  expect(router.state.location.search).toBe("");
});

test.each([
  ["/transactions?page=2", page2],
  [`/transactions?page=2&cursor=${newest}`, page2Cursor],
])("opens the same list from a copy of %s", async (address, recorded) => {
  renderApp(address);

  await counted(recorded.body.items.length);
  expect(screen.getAllByRole("button", { name: "2" })[0].getAttribute("aria-current")).toBe("page");
});

test("goes from past the last page to the last one, in the same history entry", async () => {
  const { router } = renderApp("/transactions?page=9");

  await waitFor(() => expect(router.state.location.search).toBe("?page=2"));
  expect(router.state.historyAction).toBe("REPLACE");
});

const searchBox = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Search transactions" });
const type = (value: string) => fireEvent.change(searchBox(), { target: { value } });
const submit = () => fireEvent.keyDown(searchBox(), { key: "Enter" });

test("searches on Enter, not on the way, in one history entry which Back leaves", async () => {
  const { router } = renderApp(`/transactions?page=2&cursor=${newest}`);
  await counted(page2Cursor.body.items.length);

  type("no");
  type("nostore");
  expect(router.state.location.search).toBe(`?page=2&cursor=${newest}`);
  submit();

  await counted(search.body.items.length);
  expect(router.state.location.search).toBe("?search=nostore");

  await act(() => router.navigate(-1));
  await counted(page2Cursor.body.items.length);
  expect(searchBox().value).toBe("");

  await act(() => router.navigate(1));
  await counted(search.body.items.length);
  expect(searchBox().value).toBe("nostore");
});

test("adds no history entry for the search already shown", async () => {
  const { router } = renderApp("/transactions?search=nostore");
  await counted(search.body.items.length);

  submit();

  expect(router.state.historyAction).toBe("POP");
});

test("starts over from a search which finds nothing", async () => {
  const { router } = renderApp("/transactions?search=zzz");
  await table();

  fireEvent.click(screen.getByRole("button", { name: "Reset filters" }));

  await counted(40);
  expect(router.state.location.search).toBe("");
  expect(searchBox().value).toBe("");
});

const current = (query: string) => `${window.location.origin}/transactions${query}`;

test("says which filters of the address it does not apply, sends none and keeps them", async () => {
  const { router } = renderApp("/transactions?method=GET&method=PUT&tpdexmin=40");
  // The answer without any filter: the handlers refuse a request which would send one.
  await counted(40);

  const notice = screen.getByRole("note");
  expect(text(notice)).toContain("Filters are not applied here yet: method, TPDEX.");
  expect(within(notice).getByRole("link").getAttribute("href")).toBe(current("?method=GET&method=PUT&tpdexmin=40"));

  toPage("2");
  await waitFor(() =>
    expect(router.state.location.search).toBe(`?method=GET&method=PUT&tpdexmin=40&page=2&cursor=${newest}`),
  );
});

test("says nothing about filters without one", async () => {
  renderApp("/transactions");
  await table();

  expect(screen.queryByRole("note")).toBeNull();
});

test.each([
  ["?search=nostore&method=GET&status=5xx&tag=env%3Aprod&selected=abc", "?search=nostore&method=GET&status=5xx"],
  ["", ""],
])("links, from %j, to the current dashboard with %j", async (query, kept) => {
  renderApp(`/transactions${query}`);
  await table();

  const link = screen.getByRole("link", { name: "Open in the current dashboard" });

  expect(link.getAttribute("href")).toBe(current(kept));
});
