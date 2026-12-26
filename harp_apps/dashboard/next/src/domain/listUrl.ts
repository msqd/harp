/**
 * The state of the transactions list, as its address holds it. The names are the current dashboard's, so that an
 * address reads the same in both.
 */
export interface ListState {
  /** From 1. What is no page number is kept as written, for the API to refuse it. */
  page: number | string;
  search: string;
  /** The newest transaction of page 1: the other pages count from it, so that new traffic does not shift them. */
  cursor: string;
}

function readPage(written: string | null): ListState["page"] {
  if (!written) {
    return 1;
  }
  const page = Number(written);
  return Number.isSafeInteger(page) ? Math.max(1, page) : written;
}

export function readList(params: URLSearchParams): ListState {
  return {
    page: readPage(params.get("page")),
    search: params.get("search") ?? "",
    cursor: params.get("cursor") ?? "",
  };
}

/** The query string of `GET /api/transactions` for a list. */
export function apiQuery({ page, search, cursor }: ListState) {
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
  return query.toString();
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

/** The address of a search, from its first page. */
export function searching(params: URLSearchParams, search: string) {
  return changed(params, { search, page: "", cursor: "" });
}

/** The filters an address may hold, by the name a reader knows each under. */
const FILTERS = {
  endpoint: "endpoint",
  method: "method",
  status: "status",
  flag: "flag",
  tpdexmin: "TPDEX",
  tpdexmax: "TPDEX",
  tag: "tag",
  from: "period",
  to: "period",
};

export function unappliedFilters(params: URLSearchParams) {
  const names = Object.entries(FILTERS)
    .filter(([parameter]) => params.get(parameter))
    .map(([, name]) => name);
  return [...new Set(names)];
}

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
