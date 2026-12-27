import { expect, test } from "vitest";
import { atNow } from "./listFilters";
import { apiQuery, facetsQuery, forCurrentDashboard, onPage, readList, searching, startingOver } from "./listUrl";

const read = (address: string) => readList(new URLSearchParams(address));

test.each([
  ["", { page: 1, search: "", cursor: "" }],
  ["search=logo&page=2&cursor=abc", { page: 2, search: "logo", cursor: "abc" }],
  ["page=0", { page: 1, search: "", cursor: "" }],
  ["page=-3", { page: 1, search: "", cursor: "" }],
  ["page=", { page: 1, search: "", cursor: "" }],
])("reads the list of %j", (address, state) => {
  expect(read(address)).toMatchObject(state);
});

test.each([
  ["", ""],
  ["page=1&cursor=abc", ""],
  ["page=2", "page=2"],
  ["page=2&cursor=abc", "page=2&cursor=abc"],
  ["search=logo", "search=logo"],
  ["search=a+%26+b&page=3&cursor=abc", "page=3&cursor=abc&search=a+%26+b"],
  // Not a page number: the API says so, in the words the reader gets.
  ["page=nope", "page=nope"],
  ["page=2.5", "page=2.5"],
  ["status=5xx&method=GET,PUT&tpdexmin=40&selected=abc", "method=GET&method=PUT&status=5xx&tpdexmin=40"],
  ["tag=a%3Ab&page=2&search=x&period=1h", "page=2&search=x&tag=a%3Ab&period=1h"],
])("asks the API, for %j, for %j", (address, query) => {
  expect(apiQuery(read(address))).toBe(query);
});

const written = (address: string, change: (params: URLSearchParams) => URLSearchParams) =>
  change(new URLSearchParams(address)).toString();

test.each([
  ["", 2, "abc", "page=2&cursor=abc"],
  ["search=logo&page=2&cursor=abc", 3, "abc", "search=logo&page=3&cursor=abc"],
  // Page 1 is where new traffic shows up: nothing holds it back.
  ["search=logo&page=2&cursor=abc", 1, "abc", "search=logo"],
  // A deep link without cursor: none is known.
  ["page=2", 3, "", "page=3"],
  // What this list does not read stays in the address.
  ["method=GET&method=PUT", 2, "abc", "method=GET&method=PUT&page=2&cursor=abc"],
])("goes from %j to page %i", (address, page, cursor, next) => {
  expect(written(address, (params) => onPage(params, page, cursor))).toBe(next);
});

test.each([
  ["", "logo", "search=logo"],
  ["search=logo&page=3&cursor=abc", "png", "search=png"],
  ["search=logo&page=2&cursor=abc&method=GET", "", "method=GET"],
])("searches, from %j, for %j from page 1", (address, text, next) => {
  expect(written(address, (params) => searching(params, text))).toBe(next);
});

// The filters do not narrow the counts, and a page has none.
test.each([
  ["", ""],
  ["method=GET&tag=a%3Ab&tpdexmin=0&page=2&cursor=x", ""],
  ["search=logo&method=GET&period=24h", "search=logo&period=24h"],
  ["from=2026-10-01&to=nope", "from=2026-10-01&to=nope"],
])("asks for the counts of %j with %j", (address, query) => {
  expect(facetsQuery(read(address))).toBe(query);
});

test("starts over without search, filter nor page", () => {
  expect(written("search=a&method=GET&page=2&cursor=c&selected=z", startingOver)).toBe("selected=z");
});

const NOW = new Date("2026-10-01T12:30:00Z");

test.each([
  ["1h", "2026-10-01T11:30:00Z"],
  ["24h", "2026-09-30T12:30:00Z"],
  ["7d", "2026-09-24T12:30:00Z"],
  ["30d", "2026-09-01T12:30:00Z"],
])("sends the last %s as the date they start at when asked", (period, from) => {
  expect([...new URLSearchParams(atNow(`search=a&period=${period}`, NOW))]).toEqual([
    ["search", "a"],
    ["from", from],
  ]);
});

test("sends a query without a preset as it is", () => {
  expect(atNow("from=2026-10-01&tag=a%3Ab", NOW)).toBe("from=2026-10-01&tag=a%3Ab");
});

test("gives the current dashboard what it reads under the same names, and nothing else", () => {
  const understood =
    "search=a&page=2&cursor=b&endpoint=orders&method=GET&method=PUT&status=5xx&flag=favorite&tpdexmin=40&tpdexmax=90";

  expect(written(`${understood}&tag=env%3Aprod&from=x&to=y&selected=z&utm_source=u`, forCurrentDashboard)).toBe(
    understood,
  );
});
