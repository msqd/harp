export const transactionKeys = {
  all: ["transactions"] as const,
  lists: () => [...transactionKeys.all, "list"] as const,
  list: (query: string) => [...transactionKeys.lists(), query] as const,
  filters: () => [...transactionKeys.all, "filters"] as const,
  detail: (id: string) => [...transactionKeys.all, "detail", id] as const,
};
