import { act, renderHook, waitFor } from "@testing-library/react"
import { http } from "msw"
import { ReactNode } from "react"
import { QueryClient, QueryClientProvider, UseQueryResult } from "react-query"
import { describe, expect, it } from "vitest"

import { useOverviewDataQuery } from "Domain/Overview"
import { useSummaryDataQuery } from "Domain/Overview/useSummaryDataQuery"
import {
  useSystemDependenciesQuery,
  useSystemProxyQuery,
  useSystemQuery,
  useSystemSettingsQuery,
  useSystemStorageQuery,
} from "Domain/System"
import { useSystemProxyMutation } from "Domain/System/useSystemProxyQuery"
import {
  useBlobQuery,
  useSetUserFlagMutation,
  useTransactionsDetailQuery,
  useTransactionsFiltersQuery,
  useTransactionsListQuery,
} from "Domain/Transactions"
import { errorAnswers } from "tests/mocks/errors"
import { server } from "tests/mocks/node"

function renderWithQueries<T>(useHook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, retryDelay: 0 } } })
  const hook = renderHook(useHook, {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  })
  return { ...hook, client }
}

const queries: [string, string, () => UseQueryResult<unknown>][] = [
  ["useSystemQuery", "/api/system", () => useSystemQuery()],
  ["useSystemSettingsQuery", "/api/system/settings", () => useSystemSettingsQuery()],
  ["useSystemStorageQuery", "/api/system/storage", () => useSystemStorageQuery()],
  ["useSystemDependenciesQuery", "/api/system/dependencies", () => useSystemDependenciesQuery()],
  ["useSystemProxyQuery", "/api/system/proxy", () => useSystemProxyQuery()],
  ["useTransactionsListQuery", "/api/transactions", () => useTransactionsListQuery({})],
  ["useTransactionsFiltersQuery", "/api/transactions/filters", () => useTransactionsFiltersQuery()],
  ["useTransactionsDetailQuery", "/api/transactions/ABCD1234", () => useTransactionsDetailQuery("ABCD1234")],
  ["useBlobQuery", "/api/blobs/body1", () => useBlobQuery("body1")],
  ["useSummaryDataQuery", "/api/overview/summary", () => useSummaryDataQuery()],
  ["useOverviewDataQuery", "/api/overview", () => useOverviewDataQuery()],
]

describe.each(queries)("%s", (_name, path, useQueryUnderTest) => {
  it.each(Object.entries(errorAnswers))("fails a first load on a %s, then recovers", async (_status, answer) => {
    server.use(http.get(path, answer))
    const { result } = renderWithQueries(useQueryUnderTest)

    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.data).toBeUndefined()
    server.resetHandlers()

    await act(async () => void (await result.current.refetch()))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
  })

  it.each(Object.entries(errorAnswers))("keeps the last data when a refresh answers %s", async (_status, answer) => {
    const { result } = renderWithQueries(useQueryUnderTest)
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const loaded = result.current.data

    server.use(http.get(path, answer))
    await act(async () => void (await result.current.refetch()))

    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.data).toBe(loaded)
    server.resetHandlers()

    await act(async () => void (await result.current.refetch()))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
  })
})

describe.each(Object.entries(errorAnswers))("a change answered %s", (_status, answer) => {
  it("fails the remote status mutation and leaves the displayed state", async () => {
    server.use(http.put("/api/system/proxy", answer))
    const { result } = renderWithQueries(() => ({
      query: useSystemProxyQuery(),
      mutation: useSystemProxyMutation(),
    }))
    await waitFor(() => expect(result.current.query.isSuccess).toBe(true))
    const displayed = result.current.query.data

    act(() => result.current.mutation.mutate({ endpoint: "endpoint1", index: 0, action: "down" }))

    await waitFor(() => expect(result.current.mutation.isError).toBe(true))
    expect(result.current.query.data).toBe(displayed)
  })

  it.each([
    ["set", true],
    ["unset", false],
  ])("fails the mutation which would %s a flag", async (_case, value) => {
    server.use(http.all("/api/transactions/:id/flags/:flag", answer))
    const { result } = renderWithQueries(() => useSetUserFlagMutation())

    act(() => result.current.mutate({ transactionId: "ABCD1234", flag: "favorite", value }))

    await waitFor(() => expect(result.current.isError).toBe(true))
  })
})
