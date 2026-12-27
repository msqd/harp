import { SearchInput } from "@msqd/lydia/Components/Inputs/SearchInput";
import { ToastProvider, useErrorToast } from "@msqd/lydia/Components/Toast";
import { TransactionsList } from "@msqd/lydia/Elements/Transactions";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { listRow } from "../domain/listRow";
import {
  apiQuery,
  forCurrentDashboard,
  onPage,
  pageInstead,
  readList,
  searching,
  unappliedFilters,
} from "../domain/listUrl";
import { isFavorite, useFavorite, useTransactionList } from "../domain/transactions";
import { currentDashboardUrl } from "../shell/links";
import { LiveControls } from "./TransactionsControls";
import { InProgressBanner, KeptRows, ListFailure, UnappliedFilters, UpdateFailure } from "./TransactionsNotices";

/** Its detail is in the current dashboard only, until the page for it is here. */
const openTransaction = (id: string) => window.open(currentDashboardUrl(`/transactions/${id}`), "_self");

function Transactions() {
  const [params, setParams] = useSearchParams();
  const state = readList(params);
  const [paused, setPaused] = useState(false);
  const { list, kept, since, failure, refetch } = useTransactionList(apiQuery(state), paused);
  const toast = useErrorToast();
  const setFavorite = useFavorite((error, change) =>
    toast(change.favorite ? "The favourite was not added" : "The favourite was not removed", error.message),
  );
  const filters = unappliedFilters(params);
  const page = typeof state.page === "number" ? state.page : 1;

  // Kept rows tell nothing about this list: neither where its next pages count from, nor whether this one exists.
  const answer = kept ? undefined : list;
  const cursor = page === 1 ? (answer?.items[0]?.id ?? "") : state.cursor;

  const search = (text: string) => {
    const next = searching(params, text);
    if (next.toString() !== params.toString()) {
      setParams(next);
    }
  };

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
          setSearch={search}
          // lydia 0.13.0 keeps a margin above the box for a label, which would set it off the buttons.
          className="max-w-md [&>div]:mt-0"
        />
        <LiveControls
          paused={paused}
          onPausedChange={(next) => {
            setPaused(next);
            if (!next) {
              refetch();
            }
          }}
          onRefresh={refetch}
        />
      </div>
      {filters.length > 0 ? (
        <UnappliedFilters
          names={filters}
          currentDashboard={currentDashboardUrl(`/transactions?${forCurrentDashboard(params)}`)}
        />
      ) : null}
      {failure && shown ? <UpdateFailure message={failure.message} since={since} /> : null}
      {shown?.inProgress ? <InProgressBanner count={shown.inProgress} /> : null}
      <div>
        <KeptRows shown={kept} />
        {failure && !shown ? (
          <ListFailure message={failure.message} />
        ) : (
          <TransactionsList
            aria-busy={kept}
            transactions={shown?.items.map(listRow) ?? []}
            search={state.search}
            isLoading={!shown}
            onResetFilters={state.search ? () => search("") : undefined}
            page={page}
            total={shown?.total}
            pageCount={shown?.pages}
            itemsPerPage={shown?.perPage}
            onPageChange={(next) => setParams(onPage(params, next, cursor))}
            favorites={new Set(shown?.items.filter(isFavorite).map((item) => item.id))}
            onFavoriteChange={(id, next) => setFavorite({ id, favorite: next })}
            onRowClick={openTransaction}
            // Under 1024 px each row stacks; the date is what a phone does without.
            columnsFrom={{ date: 640 }}
            // The list keeps no selection: a row leaves the page.
            selectedId={null}
          />
        )}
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
