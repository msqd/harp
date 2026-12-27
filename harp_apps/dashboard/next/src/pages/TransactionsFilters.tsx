import { Button } from "@msqd/lydia/Components/Buttons";
import { Card } from "@msqd/lydia/Components/Cards";
import { DateRangeFacet, FacetList, FacetResetLink, MultipleChoiceFacet } from "@msqd/lydia/Components/Facets";
import { PerformanceFacet } from "@msqd/lydia/Elements/Facets";
import type { DateRangeFilter, FilterMeta, MinMaxFilter } from "@msqd/lydia/Models";
import { type ComponentProps, type ReactNode, useEffect, useRef } from "react";
import {
  type Filter,
  hasFilters,
  instant,
  type ListFilters,
  type Period,
  PRESETS,
  periodFromFacet,
  periodToFacet,
} from "../domain/listFilters";
import { useGradualChange } from "./useGradualChange";

type Facets = Apps.Dashboard.TransactionFilters;
type Change = <Name extends Filter>(name: Name, value: ListFilters[Name]) => void;

export interface TransactionsFiltersProps extends Omit<ComponentProps<"section">, "onChange" | "onReset"> {
  filters: ListFilters;
  /** What the filters offer. Without it, they show what the address selects. */
  facets: Facets | undefined;
  /** The counts of `facets` are those of the list. */
  counted: boolean;
  /** Why the facets could not be read, or read again. */
  failure?: string;
  onChange: Change;
  onReset: () => void;
}

/**
 * Text of the traffic, as a label: what is not seen, or changes how the rest reads (control characters, writing
 * direction), is written as its code.
 */
const printable = (text: string) =>
  text.replace(/[\p{Cc}\p{Bidi_Control}\u200b-\u200d\u2028\u2029\ufeff]/gu, (character) => {
    const code = character.codePointAt(0) ?? 0;
    return `\\u${code.toString(16).padStart(4, "0")}`;
  });

const byLabel = (a: FilterMeta, b: FilterMeta) =>
  (a.label ?? "").localeCompare(b.label ?? "", undefined, { numeric: true });

/** Longer, a label is cut by the width of the panel: lydia 0.13.0 shows it whole in a tooltip only when told to. */
const CUT = 16;

/**
 * The options of a filter: those the API offers, and those selected it does not know, `unknown` saying what can be said
 * of them. In a stable order when the API has none: the options do not move under the reader as they are counted.
 */
function optionsOf(
  offered: { name: string; count: number }[],
  selected: string[],
  { counted, label = printable, unknown, sorted = false }: OptionRules,
): FilterMeta[] {
  const names = new Set(offered.map(({ name }) => name));
  const options: (FilterMeta & { label: string })[] = [
    ...offered.map(({ name, count }) => ({ name, label: label(name), count: counted ? count : undefined })),
    ...selected.filter((name) => !names.has(name)).map((name) => ({ name, label: label(name), ...unknown?.(name) })),
  ];
  const described = options.map((option) =>
    option.label.length > CUT ? { description: option.label, ...option } : option,
  );
  return sorted ? described.sort(byLabel) : described;
}

interface OptionRules {
  counted: boolean;
  label?: (name: string) => string;
  unknown?: (name: string) => Partial<FilterMeta>;
  sorted?: boolean;
}

/** `key:value` as a reader writes it. */
const tagLabel = (pair: string) => printable(pair.replace(":", "="));

const tagPairs = (tags: Facets["tags"]["values"]) =>
  Object.entries(tags).flatMap(([key, values]) => values.map(({ name, count }) => ({ name: `${key}:${name}`, count })));

function choiceFilters({ facets, counted, filters }: Pick<TransactionsFiltersProps, "facets" | "counted" | "filters">) {
  // The API filters on the values it offers only: a list is not narrowed by another one.
  const ignored = (name: string) =>
    facets
      ? {
          label: `${printable(name)} (ignored)`,
          description: "Not a value of this filter: it does not narrow the list",
        }
      : {};
  const flagLabel = (name: string) => (name === "NULL" ? (facets?.flag.fallbackName ?? "no flag") : printable(name));
  return [
    {
      name: "endpoint",
      title: "Endpoint",
      // Every endpoint with a transaction is offered.
      options: optionsOf(facets?.endpoint.values ?? [], filters.endpoint, {
        counted,
        unknown: () => (counted ? { count: 0 } : {}),
        sorted: true,
      }),
    },
    {
      name: "method",
      title: "Method",
      options: optionsOf(facets?.method.values ?? [], filters.method, { counted, unknown: ignored }),
    },
    {
      name: "status",
      title: "Status",
      options: optionsOf(facets?.status.values ?? [], filters.status, { counted, unknown: ignored }),
    },
    {
      name: "flag",
      title: "Flags",
      options: optionsOf(facets?.flag.values ?? [], filters.flag, { counted, label: flagLabel, unknown: ignored }),
    },
    {
      name: "tag",
      title: "Tags",
      // The most frequent values of each key are offered: nothing is known of the others.
      options: optionsOf(tagPairs(facets?.tags.values ?? {}), filters.tag, {
        counted,
        label: tagLabel,
        sorted: true,
      }),
    },
  ] as const;
}

const note = "-mt-1 px-4 pb-3 text-xs text-gray-600 wrap-anywhere";

const moment = (written: string) =>
  instant(written)?.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "medium" }) ??
  `“${printable(written)}”`;

/** The exact dates: the fields under the presets show no second, and nothing of what is no date. */
function PeriodNote({ from, to }: Period) {
  const text = [from && `From ${moment(from)}`, to && `${from ? "to" : "Until"} ${moment(to)}`]
    .filter(Boolean)
    .join(" ");
  return text ? <p className={note}>{text}</p> : null;
}

function PeriodFacet({ value, onChange }: { value: Period; onChange: (value: Period) => void }) {
  const period = useGradualChange<DateRangeFilter | undefined, Period>({
    value,
    toShown: (kept) => periodToFacet(kept),
    toKept: periodFromFacet,
    keep: onChange,
  });
  return (
    <div data-facet {...period.around}>
      <DateRangeFacet
        name="period"
        title="Period"
        headingLevel={3}
        precision="hour"
        presets={PRESETS}
        filters={{ period: period.shown }}
        onFiltersChange={(_, next) => {
          const range = next as DateRangeFilter | undefined;
          period.change(range, { settled: range?.preset !== "custom" });
        }}
      />
      <PeriodNote {...value} />
    </div>
  );
}

function TpdexFacet({ value, onChange }: { value: MinMaxFilter; onChange: (value: MinMaxFilter) => void }) {
  const range = useGradualChange<MinMaxFilter, MinMaxFilter>({
    value,
    toShown: (kept) => kept,
    toKept: (shown) => shown,
    keep: onChange,
  });
  const { min, max } = range.shown;
  return (
    <div data-facet {...range.around}>
      <PerformanceFacet
        name="tpdex"
        title="TPDEX"
        headingLevel={3}
        filters={{ tpdex: range.shown }}
        onFiltersChange={(_, next) => range.change((next as MinMaxFilter | undefined) ?? {}, { settled: !next })}
      />
      {min !== undefined || max !== undefined ? (
        // The thumbs stop at each rating, the scores of an address may be any.
        <p className={note}>
          Scores from {min ?? 0} to {max ?? 100}
        </p>
      ) : null}
    </div>
  );
}

/**
 * A "reset" link goes away once used, as does the box of a value the API does not offer: the focus then goes to the
 * title of its filter, or to the panel, and not to the top of the page. lydia 0.13.0 leaves it to the page.
 */
function useFocusInPanel() {
  const panel = useRef<HTMLElement>(null);
  const used = useRef<{ control: Element; filter: Element | null } | null>(null);

  useEffect(() => {
    if (!used.current || used.current.control.isConnected) {
      return;
    }
    if (document.activeElement === document.body) {
      (used.current.filter?.querySelector("button") ?? panel.current)?.focus();
    }
    used.current = null;
  });

  return {
    ref: panel,
    onFocus: ({ target }: { target: Element }) => {
      used.current = { control: target, filter: target.closest("[data-facet]") };
    },
  };
}

function CountsNote({ failure, counted, known }: { failure?: string; counted: boolean; known: boolean }): ReactNode {
  if (failure) {
    return (
      <p role="alert" className="text-xs text-danger-700 wrap-anywhere">
        {counted ? "The counts were not updated: " : "The values and their counts could not be read: "}
        {failure}
      </p>
    );
  }
  const counting = known ? "Counting…" : "Loading the values…";
  return <p className="text-xs text-gray-600">{counted ? "Counts follow the search and the period." : counting}</p>;
}

/** What narrows the list. It holds nothing: the filters are those of the address. */
export function TransactionsFilters({
  filters,
  facets,
  counted,
  failure,
  onChange,
  onReset,
  ...props
}: TransactionsFiltersProps) {
  const focus = useFocusInPanel();
  const choice = ({ name, title, options }: ReturnType<typeof choiceFilters>[number]) =>
    // Nothing to say of a filter while its values are not known.
    facets || options.length > 0 ? (
      <div key={name} data-facet>
        <MultipleChoiceFacet
          name={name}
          title={title}
          headingLevel={3}
          countsCaption=""
          options={options}
          filters={{ [name]: filters[name] }}
          onFiltersChange={(_, next) => onChange(name, (next as string[] | undefined) ?? [])}
        />
      </div>
    ) : null;
  const [endpoint, method, status, flag, tag] = choiceFilters({ facets, counted, filters });
  return (
    <section aria-label="Filters" tabIndex={-1} {...props} {...focus}>
      {/* Not lydia's `TransactionsFiltersSidebar`: in 0.13.0 its counts always "cover all transactions". */}
      <Card
        hasDefaultPadding={false}
        headerClassName="space-y-1 px-4 py-3 sm:px-4"
        header={
          <>
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium text-gray-900">Filters</h2>
              {hasFilters(filters) ? (
                <FacetResetLink title="all filters" onReset={onReset}>
                  reset all
                </FacetResetLink>
              ) : null}
            </div>
            <CountsNote failure={failure} counted={counted} known={facets !== undefined} />
          </>
        }
      >
        <FacetList>
          <PeriodFacet value={filters.period} onChange={(value) => onChange("period", value)} />
          {[endpoint, method, status, flag].map(choice)}
          <TpdexFacet value={filters.tpdex} onChange={(value) => onChange("tpdex", value)} />
          {/* Last, as there may be many. */}
          {choice(tag)}
        </FacetList>
      </Card>
    </section>
  );
}

export interface FiltersToggleProps extends ComponentProps<"button"> {
  open: boolean;
  active: number;
}

/** Shows and hides the filters, and says how many narrow the list either way. */
export function FiltersToggle({ open, active, ...props }: FiltersToggleProps) {
  return (
    <Button variant="secondary" aria-expanded={open} {...props}>
      {active > 0 ? `Filters (${active} active)` : "Filters"}
    </Button>
  );
}
