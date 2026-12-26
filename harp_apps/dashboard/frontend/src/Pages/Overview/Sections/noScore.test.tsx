import { render, screen } from "@testing-library/react"
import { ErrorBoundary } from "react-error-boundary"
import { MemoryRouter } from "react-router"
import { describe, expect, it, vi } from "vitest"

import TpdexBadge from "Components/Badges/TpdexBadge.tsx"
import { Duration } from "Pages/Transactions/Components/Duration.tsx"
import { useSummaryDataQuery } from "Domain/Overview/useSummaryDataQuery.tsx"
import { renderWithClient } from "tests/utils.tsx"

import { TransactionsHistoryOnQuerySuccess } from "./Components/TransactionsHistoryOnQuerySuccess.tsx"
import { SummarySection } from "./SummarySection.tsx"

vi.mock("Domain/Overview/useSummaryDataQuery.tsx", () => ({ useSummaryDataQuery: vi.fn() }))

const history = (meanTpdex: number | null) => (
  <TransactionsHistoryOnQuerySuccess
    data={{
      meanDuration: 0,
      meanTpdex,
      errors: { count: 0, rate: 0 },
      transactions: [],
      timeRange: "7d",
      count: 0,
    }}
  />
)

const summary = (mean: number | null) => {
  const rate = { rate: 0, period: "day", data: [] }
  vi.mocked(useSummaryDataQuery).mockReturnValue({
    isSuccess: true,
    data: { tpdex: { mean, data: [] }, transactions: rate, errors: rate },
  } as unknown as ReturnType<typeof useSummaryDataQuery>)
}

// the charts are loaded lazily: the page shows up once they are
const renderHistory = async (meanTpdex: number | null) => {
  render(history(meanTpdex))
  await screen.findByText("Mean duration:")
}

const renderSummary = async (mean: number | null) => {
  summary(mean)
  renderWithClient(
    <MemoryRouter>
      <ErrorBoundary FallbackComponent={() => null}>
        <SummarySection />
      </ErrorBoundary>
    </MemoryRouter>,
  )
  await screen.findAllByText("24h average")
}

describe("without a score", () => {
  it("has no badge", () => {
    const { container } = render(<TpdexBadge score={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it("shows no grade over a range", async () => {
    await renderHistory(null)
    expect(screen.queryByTitle(/score:/)).toBeNull()
  })

  it("shows no grade over the last 24 hours", async () => {
    await renderSummary(null)
    expect(screen.queryByTitle(/score:/)).toBeNull()
  })
})

describe("with a score of zero", () => {
  it("grades a range", async () => {
    await renderHistory(0)
    expect(screen.getByTitle("score: 0").textContent).toContain("G")
  })

  it("grades the last 24 hours", async () => {
    await renderSummary(0)
    expect(screen.getByTitle("score: 0").textContent).toContain("G")
  })
})

describe("a transaction", () => {
  it("has a badge for a score of zero, none without a score", () => {
    const { rerender } = render(<Duration duration={1} tpdex={0} cached={false} noCache={false} />)
    expect(screen.getByTitle("score: 0").textContent).toContain("G")

    rerender(<Duration duration={1} tpdex={null} cached={false} noCache={false} />)
    expect(screen.queryByTitle(/score:/)).toBeNull()
  })
})
