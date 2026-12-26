import { QueryClient } from "react-query"

import { retryUnlessRefused } from "./retryUnlessRefused.ts"

export function createQueryClient() {
  return new QueryClient({ defaultOptions: { queries: { retry: retryUnlessRefused } } })
}
