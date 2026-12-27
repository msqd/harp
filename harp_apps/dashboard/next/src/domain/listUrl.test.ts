import { expect, test } from "vitest";
import { apiQuery, forCurrentDashboard, onPage, readList, searching, unappliedFilters } from "./listUrl";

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
  // The filters of the current dashboard are not sent yet.
  ["method=GET&status=5xx&tpdexmin=40&selected=abc", ""],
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

test.each([
  ["search=a&page=2&cursor=b", []],
  ["method=GET&method=PUT&status=5xx", ["method", "status"]],
  ["tpdexmax=90&tpdexmin=40&flag=favorite&endpoint=orders", ["endpoint", "flag", "TPDEX"]],
  ["tag=env%3Aprod&from=2026-01-01&to=2026-02-01", ["tag", "period"]],
  ["method=&selected=abc&utm_source=x", []],
])("names the filters of %j it does not apply", (address, names) => {
  expect(unappliedFilters(new URLSearchParams(address))).toEqual(names);
});

test("gives the current dashboard what it reads under the same names, and nothing else", () => {
  const understood =
    "search=a&page=2&cursor=b&endpoint=orders&method=GET&method=PUT&status=5xx&flag=favorite&tpdexmin=40&tpdexmax=90";

  expect(written(`${understood}&tag=env%3Aprod&from=x&to=y&selected=z&utm_source=u`, forCurrentDashboard)).toBe(
    understood,
  );
});
