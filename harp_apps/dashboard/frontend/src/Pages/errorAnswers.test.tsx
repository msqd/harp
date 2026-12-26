import { act, fireEvent, render, waitFor } from "@testing-library/react"
import { http, HttpResponse, RequestHandler } from "msw"
import { ReactElement } from "react"
import { QueryClient, QueryClientProvider } from "react-query"
import { MemoryRouter } from "react-router"
import { describe, expect, it } from "vitest"

import { RightNav } from "Components/Layout/RightNav"
import { Page } from "Components/Page"
import { Transaction } from "Models/Transaction"
import { errorAnswers } from "tests/mocks/errors"
import { server } from "tests/mocks/node"
import { Tab } from "ui/Components/Tabs"

import OverviewPage from "./Overview/OverviewPage.tsx"
import { TransactionDataTable } from "./Transactions/Components/List/TransactionDataTable.tsx"
import { MessageBody } from "./Transactions/Components/MessageBody.tsx"
import { MessageHeaders } from "./Transactions/Components/MessageHeaders.tsx"
import TransactionListPage from "./Transactions/TransactionListPage.tsx"
import { SystemTopologyTabPanel } from "./System/SystemTopologyTabPanel.tsx"

const BANNER = /data could not be refreshed/i
const BOUNDARY = /an error has occurred in this component/i

const pages = [
  {
    name: "the overview page",
    element: <OverviewPage />,
    path: "/api/overview/summary",
    // the rate shown by the transactions card of the summary
    loaded: /4242/,
  },
  {
    name: "the transactions page",
    element: <TransactionListPage TransactionDataTable={TransactionDataTable} />,
    path: "/api/transactions",
    loaded: /Showing 2 of/,
  },
  {
    name: "the system page",
    // as SystemPage does: the Page is the error boundary of its panels
    element: (
      <Page>
        <SystemTopologyTabPanel />
      </Page>
    ),
    path: "/api/system/proxy",
    loaded: /^up$/,
  },
]

const summary = {
  tpdex: { mean: 90, data: [] },
  transactions: { rate: 4242, period: "min", data: [] },
  errors: { rate: 1, period: "min", data: [] },
}

const transactions = {
  items: [
    { id: "ONE", started_at: "2021-08-20T20:00:00Z", messages: [] },
    { id: "TWO", started_at: "2021-08-20T20:00:00Z", messages: [] },
  ],
  total: 2,
  pages: 1,
  perPage: 40,
}

function renderPage(element: ReactElement, ...overrides: RequestHandler[]) {
  server.use(
    ...overrides,
    http.get("/api/overview/summary", () => HttpResponse.json(summary)),
    http.get("/api/transactions", () => HttpResponse.json(transactions)),
  )
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const result = render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Tab.Group>{element}</Tab.Group>
      </MemoryRouter>
    </QueryClientProvider>,
  )
  return { ...result, refresh: () => act(() => client.refetchQueries()) }
}

describe.each(pages)("$name", ({ element, path, loaded }) => {
  it.each(Object.entries(errorAnswers))("says so when the first load answers %s", async (_status, answer) => {
    const result = renderPage(element, http.get(path, answer))

    await result.findByText(BOUNDARY)
  })

  it("loads again once the server answers", async () => {
    const result = renderPage(element, http.get(path, errorAnswers[500], { once: true }))
    await result.findByText(BOUNDARY)
    result.unmount()

    // what "Reload this page" does: the page again, against a server which answers
    const reloaded = renderPage(element)

    await reloaded.findAllByText(loaded)
    expect(reloaded.queryByText(BOUNDARY)).toBeNull()
  })

  it.each(Object.entries(errorAnswers))("keeps the last data when a refresh answers %s", async (_status, answer) => {
    const result = renderPage(element)
    await result.findAllByText(loaded)

    server.use(http.get(path, answer, { once: true }))
    await result.refresh()

    await result.findAllByText(BANNER)
    expect(result.getAllByText(loaded)).not.toHaveLength(0)
    expect(result.queryByText(BOUNDARY)).toBeNull()

    await result.refresh()
    await waitFor(() => expect(result.queryByText(BANNER)).toBeNull())
  })
})

describe("what stays on screen when a refresh fails", () => {
  it.each([
    ["the version and user", <RightNav />, "/api/system", /v\.test version/],
    [
      "the pagination",
      <TransactionListPage TransactionDataTable={TransactionDataTable} />,
      "/api/transactions",
      /Showing 2 of/,
    ],
    ["a message body", <MessageBody id="body1" />, "/api/blobs/body1", /body1/],
    ["message headers", <MessageHeaders id="headers2" />, "/api/blobs/headers2", /content-type/],
  ])("keeps %s", async (_case, element, path, loaded) => {
    const result = renderPage(element)
    await result.findAllByText(loaded)

    let answered = 0
    server.use(
      http.get(path, () => {
        answered++
        return errorAnswers[500]()
      }),
    )
    await result.refresh()

    expect(answered).toBe(1)
    expect(result.getAllByText(loaded)).not.toHaveLength(0)
  })

  it("keeps the filters", async () => {
    const facet = { values: [{ name: "one" }, { name: "two" }], current: [] }
    let answered = 0
    const result = renderPage(
      <TransactionListPage TransactionDataTable={TransactionDataTable} />,
      // every facet the sidebar can show, the period included
      http.get("/api/transactions/filters", () =>
        HttpResponse.json({ endpoint: facet, method: facet, status: facet, flag: facet, period: facet }),
      ),
    )
    await result.findByRole("group", { name: /^Endpoint/ })

    server.use(
      http.get("/api/transactions/filters", () => {
        answered++
        return errorAnswers[500]()
      }),
    )
    await result.refresh()

    expect(answered).toBe(1)
    expect(result.getByRole("group", { name: /^Endpoint/ })).toBeVisible()
    expect(result.getByRole("group", { name: /^Request Method/ })).toBeVisible()
    expect(result.getByRole("group", { name: /^Response Status/ })).toBeVisible()
    expect(result.getByRole("group", { name: /^Flags/ })).toBeVisible()
    expect(result.getByRole("group", { name: /^Performances Index/ })).toBeVisible()
    expect(result.getByRole("group", { name: /^Period/ })).toBeVisible()
  })

  it.each([
    ["body", <MessageBody id="body1" />, "/api/blobs/body1"],
    ["headers", <MessageHeaders id="headers2" />, "/api/blobs/headers2"],
  ])("never shows an error answer as a message %s", async (_case, element, path) => {
    let answered = false
    server.use(
      http.get(path, () => {
        answered = true
        return errorAnswers[404]()
      }),
    )
    const result = renderPage(element)

    await waitFor(() => expect(answered).toBe(true))
    await act(() => new Promise((resolve) => setTimeout(resolve, 100)))
    expect(result.container).not.toHaveTextContent("not_found")
  })
})

describe("a refused flag change", () => {
  it.each(Object.entries(errorAnswers))("puts the star back on a %s", async (_status, answer) => {
    server.use(http.put("/api/transactions/:id/flags/favorite", answer))
    const result = renderPage(<TransactionDataTable transactions={transactions.items as unknown as Transaction[]} />)
    const star = result.container.querySelector("svg")!

    fireEvent.click(star)

    expect(star.getAttribute("class")).toContain("fill-current")
    await waitFor(() => expect(star.getAttribute("class")).not.toContain("fill-current"))
  })
})
