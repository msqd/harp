import { queryOptions, useMutation, useQueryClient } from "@tanstack/react-query";
import { fetchJson, jsonQueryFn } from "../api/fetchJson";

export const transactionKeys = {
  all: ["transactions"] as const,
  lists: () => [...transactionKeys.all, "list"] as const,
  list: (query: string) => [...transactionKeys.lists(), query] as const,
  filters: () => [...transactionKeys.all, "filters"] as const,
  detail: (id: string) => [...transactionKeys.all, "detail", id] as const,
};

/** One page of the list, for the query string of `GET /api/transactions`. */
export const transactionListQuery = (query: string) =>
  queryOptions({
    queryKey: transactionKeys.list(query),
    queryFn: jsonQueryFn<Apps.Dashboard.TransactionList>(`/api/transactions${query ? `?${query}` : ""}`),
  });

/**
 * How the list follows the traffic, as in the current dashboard: every 10 s while the tab is shown, unless paused.
 */
export const liveUpdates = (paused: boolean) =>
  ({
    refetchInterval: paused ? false : 10_000,
    refetchOnWindowFocus: !paused,
    refetchOnReconnect: !paused,
  }) as const;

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

/**
 * Sets or removes the favourite flag, writing it into the cached rows: at once, and back again when the API refuses.
 */
export function useFavorite(onFailure: (error: Error, change: FavoriteChange) => void) {
  const client = useQueryClient();

  async function write({ id, favorite }: FavoriteChange) {
    const lists = transactionKeys.lists();
    // An update on its way was asked for before the change, and would undo it. A list still loading is left to load.
    await client.cancelQueries({ queryKey: lists, predicate: (query) => query.state.data !== undefined });
    client.setQueriesData<Apps.Dashboard.TransactionList>(
      { queryKey: lists },
      (list) => list && { ...list, items: list.items.map((item) => (item.id === id ? flagged(item, favorite) : item)) },
    );
  }

  return useMutation({
    mutationFn: ({ id, favorite }: FavoriteChange) =>
      fetchJson<Apps.Dashboard.TransactionFlagUpdate>(`/api/transactions/${id}/flags/${FAVORITE}`, {
        method: favorite ? "PUT" : "DELETE",
      }),
    onMutate: write,
    // Again: an update asked for while the call was out may have answered without it.
    onSuccess: (_, change) => write(change),
    onError: async (error, change) => {
      await write({ ...change, favorite: !change.favorite });
      onFailure(error, change);
    },
  });
}
