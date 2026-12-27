import { expect, test } from "vitest";
import {
  activeFilters,
  apiFilters,
  type Filter,
  filtering,
  hasFilters,
  periodFromFacet,
  periodToFacet,
  readFilters,
  unreadable,
  withoutFilters,
  withoutUnreadable,
} from "./listFilters";

const params = (address: string) => new URLSearchParams(address);
const read = (address: string) => readFilters(params(address));
const NONE = { endpoint: [], method: [], status: [], flag: [], tag: [], tpdex: {}, period: {} };

test.each([
  ["", {}],
  // Repeated or comma separated, as the API reads them.
  ["method=GET&method=PUT", { method: ["GET", "PUT"] }],
  ["method=GET,PUT&method=GET&method=", { method: ["GET", "PUT"] }],
  ["endpoint=gone&status=5xx&status=ERR&flag=NULL", { endpoint: ["gone"], status: ["5xx", "ERR"], flag: ["NULL"] }],
  // A comma and a colon belong to the value of a tag.
  ["tag=url%3Ahttp%3A%2F%2Fa%3A80%2Cb&tag=empty%3A&tag=", { tag: ["url:http://a:80,b", "empty:"] }],
  ["tpdexmin=0&tpdexmax=48", { tpdex: { min: 0, max: 48 } }],
  ["tpdexmin=1e1&tpdexmax=", { tpdex: { min: 10 } }],
  ["tpdexmin=abc&tpdexmax=0x10", {}],
  ["period=24h", { period: { preset: "24h" } }],
  ["period=2w", {}],
  ["from=2026-10-01T10:00:00Z", { period: { from: "2026-10-01T10:00:00Z" } }],
  ["from=nope&to=never", { period: { from: "nope", to: "never" } }],
  // The dates are what the API reads: they win.
  ["period=24h&from=2026-10-01", { period: { from: "2026-10-01" } }],
])("reads the filters of %j", (address, filters) => {
  expect(read(address)).toEqual({ ...NONE, ...filters });
});

test.each([
  ["", ""],
  ["method=GET,PUT&utm=x", "method=GET&method=PUT"],
  ["tag=a%3Ab%3Ac%2Cd", "tag=a%3Ab%3Ac%2Cd"],
  ["tpdexmin=0", "tpdexmin=0"],
  ["tpdexmin=nan&tpdexmax=inf", ""],
  ["from=nope", "from=nope"],
  ["period=7d", "period=7d"],
])("asks the API, for %j, for %j", (address, query) => {
  expect(new URLSearchParams(apiFilters(read(address))).toString()).toBe(query);
});

test.each<[string, string, Filter, unknown, string]>([
  ["adds a value", "search=a", "method", ["GET", "PUT"], "search=a&method=GET&method=PUT"],
  ["starts again from page 1", "page=3&cursor=x&method=GET", "status", ["5xx"], "method=GET&status=5xx"],
  ["removes a filter", "method=GET&status=5xx", "method", [], "status=5xx"],
  ["replaces comma separated values", "method=GET,PUT", "method", ["PUT"], "method=PUT"],
  ["keeps a tag as it is", "", "tag", ["url:http://a:80,b"], "tag=url%3Ahttp%3A%2F%2Fa%3A80%2Cb"],
  ["keeps 0", "", "tpdex", { min: 0, max: 0 }, "tpdexmin=0&tpdexmax=0"],
  ["opens a side of the scores", "tpdexmin=5&tpdexmax=9", "tpdex", { max: 9 }, "tpdexmax=9"],
  ["goes from dates to a preset", "from=a&to=b", "period", { preset: "1h" }, "period=1h"],
  ["goes from a preset to dates", "period=1h", "period", { from: "a", to: "b" }, "from=a&to=b"],
  ["removes the period", "period=1h&search=a", "period", {}, "search=a"],
])("%s", (_, address, name, value, next) => {
  expect(filtering(params(address), name, value as never).toString()).toBe(next);
});

test("removes every filter, and nothing else", () => {
  const address = "search=a&page=2&cursor=c&method=GET&tag=a%3Ab&tpdexmin=0&period=1h&from=x&selected=z";

  expect(withoutFilters(params(address)).toString()).toBe("search=a&selected=z");
});

test.each([
  ["", 0],
  ["method=GET&method=PUT&tag=a%3Ab", 3],
  ["tpdexmin=0&tpdexmax=40", 1],
  ["from=a&to=b", 1],
  ["period=1h&tpdexmin=abc", 1],
])("counts the active filters of %j: %i", (address, count) => {
  expect(activeFilters(read(address))).toBe(count);
  expect(hasFilters(read(address))).toBe(count > 0);
});

test("names what it cannot read, and removes that alone", () => {
  const address = params("tpdexmin=abc&tpdexmax=40&period=2w&method=GET&tag=");

  expect(unreadable(address)).toEqual(["tpdexmin=abc", "period=2w"]);
  expect(withoutUnreadable(address).toString()).toBe("tpdexmax=40&method=GET&tag=");
  expect(unreadable(params("period=2w&from=2026-10-01"))).toEqual(["period=2w"]);
});

// The tests run in Havana, 4 h behind UTC on these dates.
const NOW = new Date("2026-10-01T12:30:00Z");

test.each([
  ["nothing", {}, {}],
  [
    "dates in the time zone of the reader",
    { from: "2026-10-01T10:00:00Z", to: "2026-10-01T14:37:12+02:00" },
    { preset: "custom", startDate: "2026-10-01T06:00", endDate: "2026-10-01T08:37" },
  ],
  // Without an offset the API reads UTC.
  [
    "dates without an offset",
    { from: "2026-10-01T10:00:00", to: "2026-10-02" },
    { preset: "custom", startDate: "2026-10-01T06:00", endDate: "2026-10-01T20:00" },
  ],
  ["one bound", { to: "2026-10-01T10:00:00Z" }, { preset: "custom", startDate: "", endDate: "2026-10-01T06:00" }],
  ["what is no date", { from: "nope" }, { preset: "custom", startDate: "", endDate: "" }],
  ["a preset", { preset: "24h" as const }, { preset: "24h", to: "2026-10-01T12:30:00Z" }],
])("shows %s", (_, period, value) => {
  expect(periodToFacet(period, NOW)).toMatchObject(value);
});

test.each([
  ["a reset", undefined, {}],
  ["a preset", { preset: "7d", startDate: "a", endDate: "b", from: "c", to: "d" }, { preset: "7d" }],
  [
    "dates",
    {
      preset: "custom",
      startDate: "x",
      endDate: "y",
      from: "2026-10-01T06:00:00-04:00",
      to: "2026-10-02T06:00:00-04:00",
    },
    { from: "2026-10-01T10:00:00Z", to: "2026-10-02T10:00:00Z" },
  ],
  [
    "one date",
    { preset: "custom", startDate: "x", from: "2026-10-01T06:00:00-04:00" },
    { from: "2026-10-01T10:00:00Z" },
  ],
  ["dates removed", { preset: "custom" }, {}],
  ["a date being typed", { preset: "custom", startDate: "0202-10-01T06:00" }, undefined],
])("writes %s", (_, value, period) => {
  expect(periodFromFacet(value)).toEqual(period);
});

test("writes back the dates it was given", () => {
  const period = { from: "2026-10-01T10:00:00Z", to: "2026-10-01T12:37:12Z" };

  expect(periodFromFacet(periodToFacet(period, NOW))).toEqual(period);
});
