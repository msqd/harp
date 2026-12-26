import { ApiError } from "./useApi.ts"

/** Three more tries, as react-query does by default, except when the request is refused (4xx): asking again cannot help. */
export function retryUnlessRefused(failureCount: number, error: unknown) {
  const refused = error instanceof ApiError && error.status < 500
  return !refused && failureCount < 3
}
