import { keepPreviousData, QueryClient } from "@tanstack/react-query";
import { blobKeys } from "../domain/blobs";
import { overviewKeys } from "../domain/overview";
import { transactionKeys } from "../domain/transactions";
import { RequestError } from "./fetchJson";

/** A 4xx refuses the request: asking again cannot help. */
function refused(error: unknown) {
  return error instanceof RequestError && error.status !== null && error.status >= 400 && error.status < 500;
}

export function createQueryClient() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: (failures, error) => !refused(error) && failures < 3 } },
  });
  // A stored body never changes.
  client.setQueryDefaults(blobKeys.all, { staleTime: Number.POSITIVE_INFINITY });
  // Figures that move under the reader's eyes are asked for again when they say so.
  client.setQueryDefaults(overviewKeys.all, { refetchOnWindowFocus: false });
  // A new page or filter keeps the previous rows on screen instead of blanking them.
  client.setQueryDefaults(transactionKeys.lists(), { placeholderData: keepPreviousData });
  return client;
}
