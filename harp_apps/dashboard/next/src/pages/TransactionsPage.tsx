import { Button } from "@msqd/lydia/Components/Buttons";
import { SearchInput } from "@msqd/lydia/Components/Inputs/SearchInput";
import { ToastProvider, useErrorToast } from "@msqd/lydia/Components/Toast";
import { TransactionsList } from "@msqd/lydia/Elements/Transactions";
import { useEffect, useId, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import {
  activeFilters,
  type Filter,
  filtering,
  hasFilters,
  type ListFilters,
  unreadable,
  withoutFilters,
  withoutUnreadable,
} from "../domain/listFilters";
import { listRow } from "../domain/listRow";
import { apiQuery, facetsQuery, onPage, pageInstead, readList, searching, startingOver } from "../domain/listUrl";
import { isFavorite, useFavorite, useTransactionFacets, useTransactionList } from "../domain/transactions";
import { currentDashboardUrl } from "../shell/links";
import { LiveControls } from "./TransactionsControls";
import { FiltersToggle, TransactionsFilters } from "./TransactionsFilters";
import { IgnoredFilters, InProgressBanner, KeptRows, ListFailure, UpdateFailure } from "./TransactionsNotices";
import { useWide } from "./useWide";

/** Its detail is in the current dashboard only, until the page for it is here. */
const openTransaction = (id: string) => window.open(currentDashboardUrl(`/transactions/${id}`), "_self");

function Transactions() {
  const [params, setParams] = useSearchParams();
  const state = readList(params);
  const [paused, setPaused] = useState(false);
  const { list, kept, since, failure, refetch } = useTransactionList(apiQuery(state), paused);
  const wide = useWide();
  // Beside the list there is room for the filters: until the reader says otherwise, they show there and not on a phone.
  const [chosen, setChosen] = useState<boolean>();
  const open = chosen ?? wide;
  const facets = useTransactionFacets(facetsQuery(state), paused, open);
  const panelId = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const toast = useErrorToast();
  const setFavorite = useFavorite((error, change) =>
    toast(change.favorite ? "The favourite was not added" : "The favourite was not removed", error.message),
  );
  const ignored = unreadable(params);
  const filtered = hasFilters(state.filters);
  const page = typeof state.page === "number" ? state.page : 1;

  // Kept rows tell nothing about this list: neither where its next pages count from, nor whether this one exists.
  const answer = kept ? undefined : list;
  const cursor = page === 1 ? (answer?.items[0]?.id ?? "") : state.cursor;

  // The address asked for last: the router may not have drawn it when the next change comes, made on top of it.
  const asked = useRef(params);
  useEffect(() => {
    asked.current = params;
  }, [params]);
  /** One history entry for what changes the list, none for what does not. */
  const go = (change: (params: URLSearchParams) => URLSearchParams) => {
    const next = change(asked.current);
    if (next.toString() !== asked.current.toString()) {
      asked.current = next;
      setParams(next);
    }
  };
  const filter = <Name extends Filter>(name: Name, value: ListFilters[Name]) =>
    go((from) => filtering(from, name, value));
  const refresh = () => {
    refetch();
    if (open) {
      facets.refetch();
    }
  };
  const address = (query: URLSearchParams) => `/transactions?${query}`.replace(/\?$/, "");

  const instead = answer ? pageInstead(state, answer) : null;
  useEffect(() => {
    if (instead) {
      setParams((current) => onPage(current, instead, current.get("cursor") ?? ""), { replace: true });
    }
  }, [instead, setParams]);
  const shown = instead ? undefined : list;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SearchInput
          aria-label="Search transactions"
          placeHolder="Search endpoint, method or path"
          search={state.search}
          setSearch={(text) => go((from) => searching(from, text))}
          // lydia 0.13.0 keeps a margin above the box for a label, which would set it off the buttons.
          className="max-w-md [&>div]:mt-0"
        />
        <div className="flex flex-wrap items-center gap-2">
          <FiltersToggle
            ref={toggle}
            open={open}
            active={activeFilters(state.filters)}
            aria-controls={panelId}
            onClick={() => setChosen(!open)}
          />
          <LiveControls
            paused={paused}
            onPausedChange={(next) => {
              setPaused(next);
              if (!next) {
                refresh();
              }
            }}
            onRefresh={refresh}
          />
        </div>
      </div>
      {ignored.length > 0 ? <IgnoredFilters written={ignored} onRemove={() => go(withoutUnreadable)} /> : null}
      <div className="space-y-4 lg:flex lg:items-start lg:gap-6 lg:space-y-0">
        <div id={panelId} hidden={!open} className="space-y-4 lg:w-64 lg:shrink-0">
          <TransactionsFilters
            filters={state.filters}
            facets={facets.facets}
            counted={facets.counted}
            failure={facets.failure?.message}
            onChange={filter}
            onReset={() => go(withoutFilters)}
          />
          <Button
            variant="secondary"
            className="w-full lg:hidden"
            onClick={() => {
              setChosen(false);
              toggle.current?.focus();
            }}
          >
            Show the list
          </Button>
        </div>
        <div className="min-w-0 space-y-4 lg:flex-1">
          {failure && shown ? <UpdateFailure message={failure.message} since={since} /> : null}
          {shown?.inProgress ? <InProgressBanner count={shown.inProgress} /> : null}
          <div>
            <KeptRows shown={kept} />
            {failure && !shown ? (
              <ListFailure
                message={failure.message}
                firstPage={state.page === 1 ? undefined : address(onPage(params, 1, ""))}
                wholeList={filtered || state.search ? address(startingOver(params)) : undefined}
              />
            ) : (
              <TransactionsList
                aria-busy={kept}
                transactions={shown?.items.map(listRow) ?? []}
                search={state.search}
                filters={{ ...state.filters }}
                isLoading={!shown}
                onResetFilters={filtered || state.search ? () => go(startingOver) : undefined}
                page={page}
                total={shown?.total}
                pageCount={shown?.pages}
                itemsPerPage={shown?.perPage}
                onPageChange={(next) => go((from) => onPage(from, next, cursor))}
                favorites={new Set(shown?.items.filter(isFavorite).map((item) => item.id))}
                onFavoriteChange={(id, next) => setFavorite({ id, favorite: next })}
                onRowClick={openTransaction}
                // lydia 0.13.0 stacks the rows of a list under 1024 px, which it is on a desk beside the filters.
                // On a phone, the date is what a row does without.
                columnsFrom={wide ? null : { date: 640 }}
                // The list keeps no selection: a row leaves the page.
                selectedId={null}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function TransactionsPage() {
  return (
    <ToastProvider>
      <Transactions />
    </ToastProvider>
  );
}
