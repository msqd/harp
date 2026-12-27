import { apiFilters, type ListFilters, NO_FILTERS, readFilters, withoutFilters } from "./listFilters";

/**
 * The state of the transactions list, as its address holds it. The names are the current dashboard's, so that an
 * address reads the same in both.
 */
export interface ListState {
  /** From 1. What cannot be a page number is kept as written, for the API to refuse it. */
  page: number | string;
  search: string;
  /** The newest transaction of page 1: the other pages count from it, so that new traffic does not shift them. */
  cursor: string;
  filters: ListFilters;
}

/** What no reading makes a page number: it is left to the API to refuse, in its own words. */
const NO_NUMBER = /[^\p{Nd}\p{Cc}\s_+-]/u;

/** The API reads more than JavaScript as a number, "٣" or "1_0": not sent, so that the rows are those of page 1. */
function readPage(written: string | null): ListState["page"] {
  if (!written) {
    return 1;
  }
  const page = Number(written);
  if (Number.isSafeInteger(page)) {
    return Math.max(1, page);
  }
  return NO_NUMBER.test(written) ? written : 1;
}

export function readList(params: URLSearchParams): ListState {
  return {
    page: readPage(params.get("page")),
    search: params.get("search") ?? "",
    cursor: params.get("cursor") ?? "",
    filters: readFilters(params),
  };
}

/** The query string of `GET /api/transactions` for a list, its `period` still to be made a date by `atNow`. */
export function apiQuery({ page, search, cursor, filters }: ListState) {
  const query = new URLSearchParams();
  if (page !== 1) {
    query.set("page", String(page));
    if (cursor) {
      query.set("cursor", cursor);
    }
  }
  if (search) {
    query.set("search", search);
  }
  for (const [name, value] of apiFilters(filters)) {
    query.append(name, value);
  }
  return query.toString();
}

/** The query string of `GET /api/transactions/filters`: what its counts follow, the filters not being of it. */
export function facetsQuery({ search, filters }: ListState) {
  return apiQuery({ page: 1, cursor: "", search, filters: { ...NO_FILTERS, period: filters.period } });
}

function changed(params: URLSearchParams, values: Record<string, string>) {
  const next = new URLSearchParams(params);
  for (const [name, value] of Object.entries(values)) {
    if (value) {
      next.set(name, value);
    } else {
      next.delete(name);
    }
  }
  return next;
}

/** The address of another page of the list. */
export function onPage(params: URLSearchParams, page: number, cursor: string) {
  return changed(params, page > 1 ? { page: String(page), cursor } : { page: "", cursor: "" });
}

/**
 * The page to go to instead of one past the last, which has nothing to show: the last one, or page 1 when there is
 * none, as with a cursor older than every transaction.
 */
export function pageInstead({ page }: ListState, { items, pages }: Apps.Dashboard.TransactionList) {
  const last = Math.max(1, pages);
  return items.length === 0 && Number(page) > last ? last : null;
}

/** The address of a search, from its first page. */
export function searching(params: URLSearchParams, search: string) {
  return changed(params, { search, page: "", cursor: "" });
}

/** The address of the whole list. */
export const startingOver = (params: URLSearchParams) => searching(withoutFilters(params), "");

const CURRENT_DASHBOARD_READS = [
  "search",
  "page",
  "cursor",
  "endpoint",
  "method",
  "status",
  "flag",
  "tpdexmin",
  "tpdexmax",
];

/** The part of an address the current dashboard reads under the same names. */
export function forCurrentDashboard(params: URLSearchParams) {
  return new URLSearchParams([...params].filter(([name]) => CURRENT_DASHBOARD_READS.includes(name)));
}
