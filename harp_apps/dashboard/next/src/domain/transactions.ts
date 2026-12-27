import { queryOptions, useMutationState, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { fetchJson, jsonQueryFn } from "../api/fetchJson";

export const transactionKeys = {
  all: ["transactions"] as const,
  lists: () => [...transactionKeys.all, "list"] as const,
  list: (query: string) => [...transactionKeys.lists(), query] as const,
  filters: () => [...transactionKeys.all, "filters"] as const,
  favorite: () => [...transactionKeys.all, "favorite"] as const,
  detail: (id: string) => [...transactionKeys.all, "detail", id] as const,
};

/** One page of the list, for the query string of `GET /api/transactions`. */
export const transactionListQuery = (query: string) =>
  queryOptions({
    queryKey: transactionKeys.list(query),
    queryFn: jsonQueryFn<Apps.Dashboard.TransactionList>(`/api/transactions${query ? `?${query}` : ""}`),
  });

export interface TransactionListAnswer {
  /** What there is to show. Nothing until a first answer, and nothing once the API has refused or failed it. */
  list: Apps.Dashboard.TransactionList | undefined;
  /** `list` answered another query, and this one is still out: it tells nothing of this list. */
  kept: boolean;
  /** When `list` was read. */
  since: number;
  /** Why the last request got no answer. It holds while the list is asked for again. */
  failure: Error | null;
  refetch: () => void;
}

/**
 * What is known of a list, and since when. It follows the traffic as in the current dashboard: every 10 s while the tab
 * is shown, unless paused.
 */
export function useTransactionList(query: string, paused: boolean): TransactionListAnswer {
  const { data, dataUpdatedAt, error, isPlaceholderData, refetch } = useQuery({
    ...transactionListQuery(query),
    // Not the `keepPreviousData` of the client: given the same function at each render, TanStack Query keeps the rows as
    // they were, without a favourite accepted since.
    placeholderData: (previous) => previous,
    refetchInterval: paused ? false : 10_000,
    refetchOnWindowFocus: !paused,
    refetchOnReconnect: !paused,
  });
  const changes = useMutationState({
    filters: { mutationKey: transactionKeys.favorite(), status: "pending" },
    select: (mutation) => mutation.state.variables as FavoriteChange,
  });
  // TanStack Query forgets the error of a query without data as soon as it asks again.
  const [failed, setFailed] = useState<{ query: string; error: Error } | null>(null);
  const answered = data !== undefined && !isPlaceholderData;
  if (error && error !== failed?.error) {
    setFailed({ query, error });
  } else if (!error && answered && failed?.query === query) {
    setFailed(null);
  }

  const failure = error ?? (!answered && failed?.query === query ? failed.error : null);
  // Without rows, it would say that this query finds nothing.
  const kept = isPlaceholderData && !failure && data.items.length > 0;

  return {
    list: answered || kept ? withChanges(data, changes) : undefined,
    kept,
    since: dataUpdatedAt,
    failure,
    refetch: () => void refetch(),
  };
}

const FAVORITE = "favorite";

export const isFavorite = ({ extras }: Apps.Dashboard.Transaction) =>
  ((extras.flags as string[] | undefined) ?? []).includes(FAVORITE);

function flagged(transaction: Apps.Dashboard.Transaction, favorite: boolean) {
  const others = ((transaction.extras.flags as string[] | undefined) ?? []).filter((flag) => flag !== FAVORITE);
  return { ...transaction, extras: { ...transaction.extras, flags: favorite ? [...others, FAVORITE] : others } };
}

export interface FavoriteChange {
  id: string;
  favorite: boolean;
}

/** A list with the changes of favourites not answered yet, the last one asked for winning. */
function withChanges(list: Apps.Dashboard.TransactionList, changes: FavoriteChange[]) {
  const wanted = new Map(changes.map(({ id, favorite }) => [id, favorite]));
  return {
    ...list,
    items: list.items.map((item) => {
      const favorite = wanted.get(item.id);
      return favorite === undefined ? item : flagged(item, favorite);
    }),
  };
}

/**
 * Sets or removes the favourite flag. Until the API has answered, the change is only shown over the lists, which hold
 * what was read: once accepted it is written into them, once refused they are read again. The changes of a transaction
 * are sent one after the other, so that the last one asked for is the last one stored.
 */
export function useFavorite(onFailure: (error: Error, change: FavoriteChange) => void) {
  const client = useQueryClient();
  const lists = transactionKeys.lists();

  /**
   * Asks again for the lists on their way: asked for before the change was answered, they may come without it. One
   * without data has to be cancelled first, or its request would be kept.
   */
  function restartUnderWay() {
    const underWay = { queryKey: lists, fetchStatus: "fetching" } as const;
    void client.cancelQueries(underWay, { revert: false, silent: true });
    void client.refetchQueries(underWay);
  }

  /** `setQueriesData` would pass for a new answer: it clears the error of the last update, and changes its time. */
  function write(change: FavoriteChange) {
    for (const query of client.getQueryCache().findAll({ queryKey: lists })) {
      const list = query.state.data as Apps.Dashboard.TransactionList | undefined;
      if (list) {
        query.setState({ data: withChanges(list, [change]) });
      }
    }
  }

  return (change: FavoriteChange) => {
    // Not `useMutation`, whose scope is the same for every transaction.
    const mutation = client.getMutationCache().build(client, {
      mutationKey: transactionKeys.favorite(),
      scope: { id: `favorite ${change.id}` },
      mutationFn: ({ id, favorite }: FavoriteChange) =>
        fetchJson<Apps.Dashboard.TransactionFlagUpdate>(`/api/transactions/${id}/flags/${FAVORITE}`, {
          method: favorite ? "PUT" : "DELETE",
        }),
      onSuccess: () => {
        write(change);
        restartUnderWay();
      },
      onError: (error: Error) => {
        onFailure(error, change);
        restartUnderWay();
        void client.invalidateQueries({ queryKey: lists }, { cancelRefetch: false });
      },
    });
    mutation.execute(change).catch(() => {}); // told by `onError`
  };
}
