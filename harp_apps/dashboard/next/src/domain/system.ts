import { queryOptions } from "@tanstack/react-query";
import { jsonQueryFn } from "../api/fetchJson";

export const systemKeys = {
  all: ["system"] as const,
  info: () => [...systemKeys.all, "info"] as const,
  proxy: () => [...systemKeys.all, "proxy"] as const,
  settings: () => [...systemKeys.all, "settings"] as const,
  dependencies: () => [...systemKeys.all, "dependencies"] as const,
  storage: () => [...systemKeys.all, "storage"] as const,
};

export const systemInfoQuery = queryOptions({
  queryKey: systemKeys.info(),
  queryFn: jsonQueryFn<Apps.Dashboard.System>("/api/system"),
});
