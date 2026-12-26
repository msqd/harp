import { queryOptions, skipToken } from "@tanstack/react-query";
import { fetchBlob } from "../api/fetchJson";

export const blobKeys = {
  all: ["blobs"] as const,
  detail: (id?: string) => [...blobKeys.all, id ?? null] as const,
};

export function blobQuery(id?: string) {
  return queryOptions({
    queryKey: blobKeys.detail(id),
    queryFn: id ? ({ signal }) => fetchBlob(`/api/blobs/${encodeURIComponent(id)}`, { signal }) : skipToken,
  });
}
