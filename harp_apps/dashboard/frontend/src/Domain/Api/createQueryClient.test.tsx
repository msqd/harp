import { act, renderHook } from "@testing-library/react"
import { http, HttpResponse } from "msw"
import { ReactNode } from "react"
import { QueryClientProvider } from "react-query"
import { afterEach, describe, expect, it, vi } from "vitest"

import { useSystemQuery } from "Domain/System"
import { useTransactionsDetailQuery } from "Domain/Transactions"
import { errorAnswers } from "tests/mocks/errors"
import { server } from "tests/mocks/node"

import { createQueryClient } from "./createQueryClient"

async function requestsFor(path: string, answer: () => Response, useHook: () => { isError: boolean }) {
  vi.useFakeTimers()
  let requests = 0
  server.use(
    http.get(path, () => {
      requests++
      return answer()
    }),
  )
  const client = createQueryClient()
  const hook = renderHook(useHook, {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  })
  await act(() => vi.advanceTimersByTimeAsync(60000))
  const { isError } = hook.result.current
  hook.unmount()
  client.clear()
  return { requests, isError }
}

describe.each([
  ["a query", "/api/system", () => useSystemQuery()],
  ["the transaction detail query", "/api/transactions/ABCD1234", () => useTransactionsDetailQuery("ABCD1234")],
])("retries of %s", (_name, path, useHook) => {
  afterEach(() => vi.useRealTimers())

  it.each([401, 404] as const)("asks once on a %s", async (status) => {
    expect(await requestsFor(path, errorAnswers[status], useHook)).toMatchObject({ requests: 1 })
  })

  it.each([500, "502 in HTML"] as const)("tries three more times on a %s", async (status) => {
    expect(await requestsFor(path, errorAnswers[status], useHook)).toMatchObject({ requests: 4 })
  })

  it("tries three more times on a network error, then reports it", async () => {
    expect(await requestsFor(path, () => HttpResponse.error(), useHook)).toEqual({ requests: 4, isError: true })
  })
})
