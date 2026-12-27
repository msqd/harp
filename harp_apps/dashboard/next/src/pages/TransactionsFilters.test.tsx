import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, type MockInstance, test, vi } from "vitest";
import { atWidth } from "../testing/atWidth";
import lastDayFacets from "../testing/fixtures/transactions/filters/last-24-hours";
import everyMethod2 from "../testing/fixtures/transactions/list/every-method-page-2";
import filtered from "../testing/fixtures/transactions/list/filtered";
import lastDay from "../testing/fixtures/transactions/list/last-24-hours";
import post from "../testing/fixtures/transactions/list/method-post";
import search from "../testing/fixtures/transactions/list/search";
import list from "../testing/fixtures/transactions/list/success";
import { answer } from "../testing/handlers";
import { hold } from "../testing/hold";
import { renderApp } from "../testing/renderApp";
import { server } from "../testing/server";

let fetched: MockInstance<typeof fetch>;

beforeEach(() => {
  atWidth(1280);
  vi.useFakeTimers({ shouldAdvanceTime: true });
  // When the fixtures were recorded: a relative period is reckoned from there.
  vi.setSystemTime("2026-10-01T12:30:00Z");
  fetched = vi.spyOn(globalThis, "fetch");
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const pass = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
const asked = (path: string) =>
  fetched.mock.calls.map(([url]) => String(url)).filter((url) => url.split("?")[0] === path);
const rows = () => within(screen.getByRole("grid")).getAllByRole("row").slice(1);
const counted = (count: number) => waitFor(() => expect(rows()).toHaveLength(count));

const panel = () => screen.getByRole("region", { name: "Filters" });
const group = (name: string) => within(panel()).getByRole("group", { name });
const box = (filter: string, name: string | RegExp) =>
  within(group(filter)).getByRole<HTMLInputElement>("checkbox", { name });
const ticked = () =>
  within(panel())
    .getAllByRole<HTMLInputElement>("checkbox")
    .filter((one) => one.checked)
    .map((one) => one.closest("label, div")?.textContent ?? "");
const facetsRead = () => within(panel()).findByText("Counts follow the search and the period.");
const reset = (what: string) => within(panel()).queryByRole("button", { name: `Reset ${what}` });

/** The application at the address of a list, with its filters read. */
async function open(query = "") {
  const view = renderApp(`/transactions${query}`);
  await facetsRead();
  return { ...view, address: () => view.router.state.location.search };
}

test("offers the values of each filter, with what the API counts", async () => {
  await open();

  expect(box("Endpoint", /^orders/).labels?.[1].textContent).toBe("40");
  expect(within(group("Method")).getAllByRole("checkbox")).toHaveLength(5);
  expect(box("Status", /^ERR/).labels?.[1].textContent).toBe("2");
  expect(box("Flags", /^no flag/).labels?.[1].textContent).toBe("44");
  expect(box("Tags", /^env=production/).labels?.[1].textContent).toBe("1");
  expect(ticked()).toEqual([]);
});

test("ticks what a copied address selects, and lists it", async () => {
  await open(filtered.request.url.replace("/api/transactions", ""));

  await counted(filtered.body.items.length);
  expect(box("Endpoint", /^orders/).checked).toBe(true);
  expect(box("Method", /^GET/).checked).toBe(false);
  expect(box("Method", /^POST/).checked).toBe(true);
  expect(box("Method", /^PUT/).checked).toBe(true);
  expect(box("Status", /^2xx/).checked).toBe(true);
  expect(box("Tags", /^env=staging/).checked).toBe(true);
  expect(ticked()).toHaveLength(5);
  expect(screen.getByRole("slider", { name: "TPDEX, maximum" }).getAttribute("value")).toBe("20");
  expect(within(panel()).getByText("Scores from 93 to 100")).toBeDefined();
  expect(screen.getByRole("button", { name: "Filters (6 active)" })).toBeDefined();
});

test("narrows the list from page 1, in one history entry which Back leaves", async () => {
  const { router, address } = await open("?page=2");
  await counted(5);

  fireEvent.click(box("Method", /^POST/));

  expect(address()).toBe("?method=POST");
  expect(router.state.historyAction).toBe("PUSH");
  await counted(post.body.items.length);

  await act(() => router.navigate(-1));
  await counted(5);
  expect(address()).toBe("?page=2");
  expect(ticked()).toEqual([]);

  await act(() => router.navigate(1));
  await counted(post.body.items.length);
  expect(box("Method", /^POST/).checked).toBe(true);
});

test("keeps both of two changes made one right after the other", async () => {
  server.use(answer("transactions/list", "success"));
  const { address } = await open();

  act(() => {
    box("Method", /^GET/).click();
    box("Status", /^2xx/).click();
  });

  expect(address()).toBe("?method=GET&status=2xx");
});

test("keeps the filters from a page to another, and drops both page and cursor on a search", async () => {
  const every = "?method=GET&method=POST&method=PUT&method=DELETE&method=PATCH";
  const { address } = await open(every);
  await counted(40);

  fireEvent.click(screen.getAllByRole("button", { name: "2" })[0]);
  await counted(everyMethod2.body.items.length);
  expect(address()).toBe(`${every}&page=2&cursor=${list.body.items[0].id}`);

  server.use(answer("transactions/list", "search"));
  const searchBox = screen.getByRole("textbox", { name: "Search transactions" });
  fireEvent.change(searchBox, { target: { value: "nostore" } });
  fireEvent.keyDown(searchBox, { key: "Enter" });
  expect(address()).toBe(`${every}&search=nostore`);
});

// As in the current dashboard for these addresses: the first is no filter, the second leaves out any other method.
test("sends no filter for no box ticked, and the values of every box ticked", async () => {
  server.use(answer("transactions/list", "success"));
  const { address } = await open("?method=GET&method=POST&method=PUT&method=DELETE");

  fireEvent.click(box("Method", /^PATCH/));

  expect(address()).toBe("?method=GET&method=POST&method=PUT&method=DELETE&method=PATCH");
  expect(asked("/api/transactions").at(-1)).toBe(`/api/transactions${address()}`);

  fireEvent.click(reset("Method") as HTMLElement);
  expect(address()).toBe("");
  expect(ticked()).toEqual([]);
});

test("removes the flag filter as it was put", async () => {
  const { address } = await open();
  fireEvent.click(box("Flags", /^no flag/));
  expect(address()).toBe("?flag=NULL");

  fireEvent.click(box("Flags", /^no flag/));

  expect(address()).toBe("");
});

test("applies, shows and removes a value the filters do not offer", async () => {
  server.use(answer("transactions/list", "unknown-endpoint"));
  const { address } = await open("?endpoint=gone&method=HEAD&tag=env%3Aold");

  expect(box("Endpoint", /^gone/).labels?.[1].textContent).toBe("0");
  expect(box("Method", /^HEAD \(ignored\)/).checked).toBe(true);
  // Beyond the values listed for its key, it may well have transactions: no count is made up.
  expect(box("Tags", "env=old").checked).toBe(true);
  expect(asked("/api/transactions")[0]).toBe("/api/transactions?endpoint=gone&method=HEAD&tag=env%3Aold");

  for (const [filter, name] of [
    ["Endpoint", /^gone/],
    ["Method", /^HEAD/],
    ["Tags", /^env=old/],
  ] as const) {
    fireEvent.click(box(filter, name));
  }
  expect(address()).toBe("");
});

test("says a filter with no transaction finds nothing, and starts over", async () => {
  const { address } = await open("?status=3xx");
  expect(await screen.findByText("No transactions match these filters.", { selector: "p" })).toBeDefined();

  fireEvent.click(screen.getByRole("button", { name: "Reset filters" }));

  expect(address()).toBe("");
  await counted(40);
});

test("resets all the filters and not the search, and one filter only", async () => {
  server.use(answer("transactions/list", "success"), answer("transactions/filters", "success"));
  const { address } = await open("?search=nostore&method=GET&status=2xx&tpdexmin=0&period=24h");
  expect(reset("Endpoint")).toBeNull();

  fireEvent.click(reset("Status") as HTMLElement);
  expect(address()).toBe("?search=nostore&method=GET&tpdexmin=0&period=24h");
  expect(reset("Status")).toBeNull();

  fireEvent.click(reset("TPDEX") as HTMLElement);
  expect(address()).toBe("?search=nostore&method=GET&period=24h");

  fireEvent.click(reset("all filters") as HTMLElement);
  expect(address()).toBe("?search=nostore");
  expect(reset("all filters")).toBeNull();
});

test("leaves the focus in the panel when what was used goes away", async () => {
  server.use(answer("transactions/list", "success"));
  await open("?method=GET&endpoint=gone&tag=env%3Aold");
  const use = (control: HTMLElement) => {
    control.focus();
    fireEvent.click(control);
  };

  use(reset("Method") as HTMLElement);
  expect(document.activeElement).toBe(within(panel()).getByRole("button", { name: "Method" }));

  use(box("Tags", "env=old"));
  expect(document.activeElement).toBe(within(panel()).getByRole("button", { name: "Tags" }));

  use(reset("all filters") as HTMLElement);
  expect(document.activeElement).toBe(panel());
});

const thumb = (side: "minimum" | "maximum") => screen.getByRole<HTMLInputElement>("slider", { name: `TPDEX, ${side}` });
const slide = (side: "minimum" | "maximum", value: number) =>
  fireEvent.change(thumb(side), { target: { value: String(value) } });

test("keeps the last of the scores a drag goes through, once released", async () => {
  server.use(answer("transactions/list", "success"));
  const { router, address } = await open();
  const pushed = vi.fn();
  router.subscribe(pushed);

  fireEvent.pointerDown(thumb("maximum"));
  slide("maximum", 60);
  await pass(1);
  slide("maximum", 30);
  expect(thumb("maximum").value).toBe("30");
  expect(address()).toBe("");
  fireEvent.pointerUp(thumb("maximum"));

  await waitFor(() => expect(address()).toBe("?tpdexmin=83"));
  await pass(1);
  expect(pushed).toHaveBeenCalledTimes(1);
});

test("keeps the scores changed from the keyboard after a while, or when the focus leaves", async () => {
  server.use(answer("transactions/list", "success"));
  const { router, address } = await open();

  slide("maximum", 70);
  slide("maximum", 60);
  expect(address()).toBe("");
  await pass(0.6);
  expect(address()).toBe("?tpdexmin=31");

  slide("minimum", 60);
  fireEvent.blur(thumb("minimum"));
  // One rating alone.
  await waitFor(() => expect(address()).toBe("?tpdexmin=31&tpdexmax=48"));

  await act(() => router.navigate(-2));
  expect(address()).toBe("");
  expect(thumb("minimum").value).toBe("0");
  expect(thumb("maximum").value).toBe("80");
});

test("forgets a change on its way when the address takes another value", async () => {
  server.use(answer("transactions/list", "success"));
  const { router, address } = await open("?tpdexmin=83");

  slide("maximum", 70);
  await act(() => router.navigate("/transactions?tpdexmin=49"));
  await pass(1);

  expect(address()).toBe("?tpdexmin=49");
  expect(thumb("maximum").value).toBe("50");
});

test("shows 0 as a score, and a range the ratings do not cut", async () => {
  server.use(answer("transactions/list", "success"));
  await open("?tpdexmin=0&tpdexmax=50");

  expect(within(panel()).getByText("Scores from 0 to 50")).toBeDefined();
  expect(reset("TPDEX")).not.toBeNull();
});

const ordersOfTheDay = lastDayFacets.body.endpoint.values.find(({ name }) => name === "orders")?.count;
const preset = (name: string) => within(group("Period")).getByRole("button", { name });
const pressed = (name: string) => preset(name).getAttribute("aria-pressed") === "true";

test("lists and counts the last 24 hours, from a date reckoned at each request", async () => {
  const { address } = await open();

  fireEvent.click(preset("24 h"));

  await counted(lastDay.body.items.length);
  expect(address()).toBe("?period=24h");
  expect(pressed("24 h")).toBe(true);
  expect(asked("/api/transactions").at(-1)).toBe("/api/transactions?from=2026-09-30T12%3A30%3A00Z");
  expect(asked("/api/transactions/filters").at(-1)).toBe("/api/transactions/filters?from=2026-09-30T12%3A30%3A00Z");
  await waitFor(() => expect(box("Endpoint", /^orders/).labels?.[1].textContent).toBe(String(ordersOfTheDay)));

  server.use(answer("transactions/list", "last-24-hours"), answer("transactions/filters", "last-24-hours"));
  vi.setSystemTime("2026-10-02T12:30:00Z");
  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  expect(asked("/api/transactions").at(-1)).toMatch(/from=2026-10-01T12%3A30%3A\d\dZ$/);
  await facetsRead();
});

const date = (name: string) => within(group("Period")).getByLabelText<HTMLInputElement>(name);

test("shows the dates of an address in the time zone of the reader, to the second", async () => {
  server.use(answer("transactions/list", "success"), answer("transactions/filters", "success"));
  await open("?from=2026-10-01T10:00:00Z&to=2026-10-01T14:37:12%2B02:00");

  expect(pressed("Custom")).toBe(true);
  expect(date("Start date and time").value).toBe("2026-10-01T06:00");
  expect(date("End date and time").value).toBe("2026-10-01T08:00");
  expect(panel().textContent?.replace(/\s/g, " ")).toContain("From Oct 1, 2026, 6:00:00 AM to Oct 1, 2026, 8:37:12 AM");
});

test("starts custom dates from the preset, keeps what is typed once it is a date", async () => {
  server.use(answer("transactions/list", "success"), answer("transactions/filters", "success"));
  const { address } = await open("?period=24h");

  fireEvent.click(preset("Custom"));
  await pass(1);
  expect(address()).toMatch(/^\?from=2026-09-30T12%3A30%3A\d\dZ&to=2026-10-01T12%3A30%3A\d\dZ$/);
  const frozen = address();

  fireEvent.change(date("Start date and time"), { target: { value: "0202-09-30T08:00" } });
  await pass(1);
  expect(address()).toBe(frozen);
  expect(date("Start date and time").value).toBe("0202-09-30T08:00");

  fireEvent.change(date("Start date and time"), { target: { value: "2026-09-01T08:00" } });
  await pass(1);
  // lydia 0.13.0 cuts the other date to the hour once a half typed one was shown.
  expect(address()).toBe("?from=2026-09-01T12%3A00%3A00Z&to=2026-10-01T12%3A00%3A00Z");

  fireEvent.click(reset("Period") as HTMLElement);
  expect(address()).toBe("");
});

test("keeps the fields of custom dates open while they are empty", async () => {
  const { address } = await open();

  fireEvent.click(preset("Custom"));
  await pass(1);

  expect(address()).toBe("");
  expect(date("Start date and time").value).toBe("");
});

test("says what of the address it cannot read, and removes it", async () => {
  const { address } = await open("?tpdexmin=abc&period=2w");
  await counted(40);

  const notice = screen.getByRole("note");
  expect(notice.textContent).toContain("tpdexmin=abc, period=2w");
  fireEvent.click(within(notice).getByRole("button"));

  expect(address()).toBe("");
  expect(screen.queryByRole("note")).toBeNull();
});

test("counts the search, keeping the panel as it is meanwhile", async () => {
  const { router } = await open();
  const get = box("Method", /^GET/);
  get.focus();
  const release = hold("transactions/filters");

  await act(() => router.navigate("/transactions?search=nostore"));
  await counted(search.body.items.length);
  expect(within(panel()).getByText("Counting…")).toBeDefined();
  expect(document.activeElement).toBe(get);
  // Not the count of another search.
  expect(get.labels).toHaveLength(1);

  release();
  await facetsRead();
  expect(document.activeElement).toBe(get);
  expect(box("Method", /^GET/)).toBe(get);
  expect(get.labels?.[1].textContent).toBe("1");
});

test("counts again with the list: on time, by hand, and not while paused", async () => {
  await open();
  const both = () => [asked("/api/transactions").length, asked("/api/transactions/filters").length];
  expect(both()).toEqual([1, 1]);

  await pass(11);
  expect(both()).toEqual([2, 2]);

  fireEvent.click(screen.getByRole("button", { name: "Pause live updates" }));
  await pass(25);
  expect(both()).toEqual([2, 2]);

  fireEvent.click(screen.getByRole("button", { name: "Refresh transactions" }));
  await pass(1);
  expect(both()).toEqual([3, 3]);
});

test("lists without the facets, and says so in the panel, where a filter can still be removed", async () => {
  server.use(answer("transactions/filters", "internal-error"));
  const { router } = renderApp("/transactions?method=POST");

  await counted(post.body.items.length);
  const alert = await within(panel()).findByRole("alert");
  expect(alert.textContent).toBe("The values and their counts could not be read: Internal server error.");
  const release = hold("transactions/filters");
  await pass(11);
  expect(within(panel()).getByRole("alert")).toBe(alert);
  release();

  fireEvent.click(box("Method", "POST"));
  expect(router.state.location.search).toBe("");
  await counted(40);
});

test("keeps the last counts when they cannot be read again, and says so", async () => {
  await open();
  server.use(answer("transactions/filters", "internal-error"));

  await pass(11);

  expect((await within(panel()).findByRole("alert")).textContent).toBe(
    "The counts were not updated: Internal server error.",
  );
  expect(box("Endpoint", /^orders/).labels?.[1].textContent).toBe("40");
});

test("shows hostile text as text, and sends it back as it came", async () => {
  server.use(answer("transactions/list", "hostile"), answer("transactions/filters", "hostile"));
  const { address } = await open();
  const image = document.querySelectorAll("img, script").length;

  expect(box("Endpoint", /^<script>alert\(1\)<\/script>/)).toBeDefined();
  expect(box("Tags", /^<b>markup<\/b>=<img src=x onerror=alert\(1\)>/)).toBeDefined();
  expect(box("Tags", /^empty=/)).toBeDefined();
  expect(box("Tags", /^control=a\\u0007b\\u000ac/)).toBeDefined();
  expect(document.querySelectorAll("img, script")).toHaveLength(image);

  fireEvent.click(box("Tags", /^callback=/));
  fireEvent.click(box("Tags", /^bidi=invoice\\u202efdp\.exe/));
  fireEvent.click(box("Tags", /^empty=/));

  expect(new URLSearchParams(address()).getAll("tag")).toEqual([
    "bidi:invoice\u202efdp.exe",
    "callback:http://host:80/a,b?c=d&e=f",
    "empty:",
  ]);
  expect(asked("/api/transactions").at(-1)).toBe(`/api/transactions${address()}`);
  expect(box("Tags", /^callback=http:\/\/host:80\/a,b\?c=d&e=f/).checked).toBe(true);
});

test("tells in full, in a tooltip, the values the width of the panel cuts", async () => {
  server.use(answer("transactions/list", "hostile"), answer("transactions/filters", "hostile"));
  await open();

  expect(screen.getByTitle("<script>alert(1)</script>").textContent).toBe("<script>alert(1)</script>");
  expect(screen.getByTitle("callback=http://host:80/a,b?c=d&e=f")).toBeDefined();
  expect(screen.queryByTitle("empty=")).toBeNull();
});

test("says why a value does not narrow the list, however long it is", async () => {
  server.use(answer("transactions/list", "unknown-method"));
  await open("?method=VERSION-CONTROL");

  expect(screen.getByTitle(/^Not a value of this filter/).textContent).toBe("VERSION-CONTROL (ignored)");
});

const toggle = () => screen.getByRole("button", { name: /^Filters/ });

test("shows the filters beside the list on a desk, until hidden", async () => {
  await open("?method=POST");
  expect(toggle().getAttribute("aria-expanded")).toBe("true");

  fireEvent.click(toggle());

  expect(screen.queryByRole("region", { name: "Filters" })).toBeNull();
  expect(toggle().textContent).toBe("Filters (1 active)");
  await pass(11);
  expect(asked("/api/transactions/filters")).toHaveLength(1);
});

test("leaves the filters closed on a phone, saying how many are active, and asks for no count", async () => {
  atWidth(390);
  renderApp("/transactions?method=POST");
  await counted(post.body.items.length);

  expect(toggle().getAttribute("aria-expanded")).toBe("false");
  expect(toggle().textContent).toBe("Filters (1 active)");
  expect(asked("/api/transactions/filters")).toEqual([]);

  fireEvent.click(toggle());
  await facetsRead();
  expect(box("Method", /^POST/).checked).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Show the list" }));
  expect(toggle().getAttribute("aria-expanded")).toBe("false");
  expect(document.activeElement).toBe(toggle());
});
