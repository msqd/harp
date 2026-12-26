export const overviewKeys = {
  all: ["overview"] as const,
  summary: () => [...overviewKeys.all, "summary"] as const,
  history: (filters: { endpoint?: string; timeRange?: string }) => [...overviewKeys.all, "history", filters] as const,
};
