import { type DatePresetKey, type DateRangeFilter, formatLocalDateTime, resolveDateRange } from "@msqd/lydia/Models";

/**
 * The filters of the transactions list, as its address holds them. The names are those of the API, which are also the
 * current dashboard's; `period` is ours.
 */
export interface ListFilters {
  endpoint: string[];
  method: string[];
  status: string[];
  flag: string[];
  /** As `key:value`, split on the first colon. */
  tag: string[];
  tpdex: { min?: number; max?: number };
  period: Period;
}

export type Filter = keyof ListFilters;

/** The last hours or days, whenever the address is opened; or dates as written, for the API to refuse a wrong one. */
export interface Period {
  preset?: DatePresetKey;
  from?: string;
  to?: string;
}

export const PRESETS: DatePresetKey[] = ["1h", "24h", "7d", "30d"];

/** The API splits these on commas. A tag may hold one. */
const CHOICES = ["endpoint", "method", "status", "flag"] as const;

const PARAMETERS = [...CHOICES, "tag", "tpdexmin", "tpdexmax", "period", "from", "to"];

const distinct = (values: string[]) => [...new Set(values.filter(Boolean))];

/** What the API and JavaScript read as the same number. The API ignores the rest, or bounds with an infinity. */
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i;

const readScore = (written: string | null) =>
  written && NUMBER.test(written) && Number.isFinite(Number(written)) ? Number(written) : undefined;

const readPreset = (written: string | null) => PRESETS.find((preset) => preset === written);

/** An object without the keys which have no value. */
const compact = <T extends object>(values: T) =>
  Object.fromEntries(Object.entries(values).filter(([, value]) => value !== undefined)) as T;

function readPeriod(params: URLSearchParams): Period {
  const from = params.get("from") || undefined;
  const to = params.get("to") || undefined;
  return compact(from || to ? { from, to } : { preset: readPreset(params.get("period")) });
}

export function readFilters(params: URLSearchParams): ListFilters {
  const choices = (name: string) => distinct(params.getAll(name).flatMap((value) => value.split(",")));
  return {
    endpoint: choices("endpoint"),
    method: choices("method"),
    status: choices("status"),
    flag: choices("flag"),
    tag: distinct(params.getAll("tag")),
    tpdex: compact({ min: readScore(params.get("tpdexmin")), max: readScore(params.get("tpdexmax")) }),
    period: readPeriod(params),
  };
}

export const NO_FILTERS = readFilters(new URLSearchParams());

/** One filter as parameters, `[name, value]` pairs. */
function written<Name extends Filter>(name: Name, value: ListFilters[Name]): string[][] {
  if (Array.isArray(value)) {
    return value.map((one) => [name, one]);
  }
  const { min, max, preset, from, to } = value as ListFilters["tpdex"] & Period;
  return Object.entries({ tpdexmin: min, tpdexmax: max, period: preset, from, to })
    .filter(([, one]) => one !== undefined)
    .map(([parameter, one]) => [parameter, String(one)]);
}

/** The filters as parameters of the API, but for a `period`, which `atNow` makes a date. */
export const apiFilters = (filters: ListFilters) =>
  (Object.keys(filters) as Filter[]).flatMap((name) => written(name, filters[name]));

/** The query string to send now for one with a `period`: relative, it is reckoned at each request. */
export function atNow(query: string, now = new Date()) {
  const params = new URLSearchParams(query);
  const preset = readPreset(params.get("period"));
  if (!preset) {
    return query;
  }
  params.delete("period");
  // No end: "now" is the clock of the reader, and would hide what the server dates after it.
  params.set("from", utc(resolveDateRange({ preset }, now).from ?? ""));
  return params.toString();
}

const PARAMETERS_OF: Record<Filter, string[]> = {
  endpoint: ["endpoint"],
  method: ["method"],
  status: ["status"],
  flag: ["flag"],
  tag: ["tag"],
  tpdex: ["tpdexmin", "tpdexmax"],
  period: ["period", "from", "to"],
};

function without(params: URLSearchParams, names: string[]) {
  return new URLSearchParams([...params].filter(([name]) => !names.includes(name)));
}

/** The address with one filter changed, from the first page. */
export function filtering<Name extends Filter>(params: URLSearchParams, name: Name, value: ListFilters[Name]) {
  const next = without(params, [...PARAMETERS_OF[name], "page", "cursor"]);
  for (const [parameter, one] of written(name, value)) {
    next.append(parameter, one);
  }
  return next;
}

/** The address with no filter, from the first page. The search stays. */
export const withoutFilters = (params: URLSearchParams) => without(params, [...PARAMETERS, "page", "cursor"]);

/** How many filters the reader has to undo: each value ticked, the scores, the period. */
export function activeFilters({ tpdex, period, ...choices }: ListFilters) {
  const ranges = [tpdex, period].filter((range) => Object.keys(range).length > 0);
  return Object.values(choices).flat().length + ranges.length;
}

export const hasFilters = (filters: ListFilters) => activeFilters(filters) > 0;

/** The parameters which say nothing the API or this page can read, and narrow nothing. */
function unread(params: URLSearchParams) {
  const readable: Record<string, (value: string) => unknown> = {
    tpdexmin: readScore,
    tpdexmax: readScore,
    period: readPreset,
  };
  return [...params].filter(([name, value]) => value && name in readable && readable[name](value) === undefined);
}

export const unreadable = (params: URLSearchParams) => unread(params).map(([name, value]) => `${name}=${value}`);

export const withoutUnreadable = (params: URLSearchParams) =>
  without(
    params,
    unread(params).map(([name]) => name),
  );

/** An instant as the address holds it: the same whoever reads it, and without a `+`. */
const utc = (date: string) => new Date(date).toISOString().replace(".000Z", "Z");

const DATE = /^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?$/;

/** The instant the API reads, UTC without an offset. Nothing for what is no date, or a form of it we do not know. */
export function instant(written: string | undefined) {
  const [known, time, , , offset] = written?.match(DATE) ?? [];
  const date = new Date(known && time && !offset ? `${known}Z` : (known ?? ""));
  return Number.isNaN(date.getTime()) ? undefined : date;
}

/** The period as lydia's date range takes it: dates in the time zone of the reader. */
export function periodToFacet({ preset, from, to }: Period, now = new Date()): DateRangeFilter {
  if (preset) {
    // With its dates, for "Custom" to start from them.
    const range = resolveDateRange({ preset }, now);
    return { preset, from: utc(range.from ?? ""), to: utc(range.to ?? "") };
  }
  if (!from && !to) {
    return {};
  }
  const [start, end] = [instant(from), instant(to)];
  return {
    preset: "custom",
    startDate: start ? formatLocalDateTime(start) : "",
    endDate: end ? formatLocalDateTime(end) : "",
    ...compact({ from: start?.toISOString(), to: end?.toISOString() }),
  };
}

/** The period lydia's date range gives, or nothing while a date is being typed or is after the other. */
export function periodFromFacet(value: DateRangeFilter | undefined): Period | undefined {
  const { preset, startDate, endDate, from, to } = value ?? {};
  if (preset && preset !== "custom") {
    return { preset: readPreset(preset) };
  }
  if (!from && !to) {
    return startDate || endDate ? undefined : {};
  }
  return compact({ from: from && utc(from), to: to && utc(to) });
}
