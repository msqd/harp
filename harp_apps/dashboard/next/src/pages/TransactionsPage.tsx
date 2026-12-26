import { SearchInput } from "@msqd/lydia/Components/Inputs/SearchInput";
import { ToastProvider, useErrorToast } from "@msqd/lydia/Components/Toast";
import { TransactionsList } from "@msqd/lydia/Elements/Transactions";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { listRow } from "../domain/listRow";
import { apiQuery, forCurrentDashboard, onPage, readList, searching, unappliedFilters } from "../domain/listUrl";
import { isFavorite, liveUpdates, transactionListQuery, useFavorite } from "../domain/transactions";
import { currentDashboardUrl } from "../shell/links";
import { LiveControls } from "./TransactionsControls";
import { InProgressBanner, ListFailure, UnappliedFilters, UpdateFailure } from "./TransactionsNotices";

/** Its detail is in the current dashboard only, until the page for it is here. */
const openTransaction = (id: string) => window.open(currentDashboardUrl(`/transactions/${id}`), "_self");

function Transactions() {
  const [params, setParams] = useSearchParams();
  const state = readList(params);
  const [paused, setPaused] = useState(false);
  const { data, dataUpdatedAt, error, isPending, isPlaceholderData, refetch } = useQuery({
    ...transactionListQuery(apiQuery(state)),
    ...liveUpdates(paused),
  });
  const toast = useErrorToast();
  const favorite = useFavorite((error, change) =>
    toast(change.favorite ? "The favourite was not added" : "The favourite was not removed", error.message),
  );
  const filters = unappliedFilters(params);
  const page = typeof state.page === "number" ? state.page : 1;

  // Only the rows of page 1 itself tell where the next pages count from.
  const cursor = page === 1 && !isPlaceholderData ? (data?.items[0]?.id ?? "") : state.cursor;

  const search = (text: string) => {
    const next = searching(params, text);
    if (next.toString() !== params.toString()) {
      setParams(next);
    }
  };

  // lydia 0.13.0: its paginator reads "Showing 161 to 45" past the last page.
  const lastPage = !isPlaceholderData && data && data.items.length === 0 && page > data.pages ? data.pages : 0;
  useEffect(() => {
    if (lastPage) {
      setParams((current) => onPage(current, lastPage, current.get("cursor") ?? ""), { replace: true });
    }
  }, [lastPage, setParams]);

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
              void refetch();
            }
          }}
          onRefresh={() => void refetch()}
        />
      </div>
      {filters.length > 0 ? (
        <UnappliedFilters
          names={filters}
          currentDashboard={currentDashboardUrl(`/transactions?${forCurrentDashboard(params)}`)}
        />
      ) : null}
      {error && data ? <UpdateFailure message={error.message} since={dataUpdatedAt} /> : null}
      {data?.inProgress ? <InProgressBanner count={data.inProgress} /> : null}
      {error && !data ? (
        <ListFailure message={error.message} />
      ) : (
        <TransactionsList
          transactions={data?.items.map(listRow) ?? []}
          search={state.search}
          isLoading={isPending}
          onResetFilters={state.search ? () => search("") : undefined}
          page={page}
          total={data?.total}
          pageCount={data?.pages}
          itemsPerPage={data?.perPage}
          onPageChange={(next) => setParams(onPage(params, next, cursor))}
          favorites={new Set(data?.items.filter(isFavorite).map((item) => item.id))}
          onFavoriteChange={(id, next) => favorite.mutate({ id, favorite: next })}
          onRowClick={openTransaction}
          // Under 1024 px each row stacks; the date is what a phone does without.
          columnsFrom={{ date: 640 }}
          // The list keeps no selection: a row leaves the page.
          selectedId={null}
        />
      )}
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
