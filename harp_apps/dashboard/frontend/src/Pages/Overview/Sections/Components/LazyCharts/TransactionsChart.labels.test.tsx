import { render } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import TransactionsChart from "./TransactionsChart.tsx"

const chart = vi.hoisted(() => ({ labels: [] as string[] }))

vi.mock("echarts-for-react/lib/core", () => ({
  default: ({ option }: { option: { xAxis: { data: string[] } } }) => {
    chart.labels = option.xAxis.data
    return null
  },
}))

// UTC midnight, as the API sends day buckets
const datetime = "2026-03-01T00:00:00+00:00"
const data = [{ datetime, count: 1, errors: 0, cached: 0 }]

const labelFor = (timeRange?: string) => {
  render(<TransactionsChart data={data} timeRange={timeRange} />)
  return chart.labels[0]
}

// The zone is set here, so that the outcome does not depend on the machine's own.
describe.each([
  { zone: "America/New_York", localDay: 28, localHour: "07:00 PM" },
  { zone: "Asia/Tokyo", localDay: 1, localHour: "09:00 AM" },
])("TransactionsChart labels in $zone", ({ zone, localDay, localHour }) => {
  afterEach(() => vi.unstubAllEnvs())

  it.each([
    ["7d", "Sun, Mar 1"],
    ["1m", "Mar 1"],
    ["1y", "Mar 2026"],
    [undefined, "3/1/2026"],
  ])("shows the UTC date of a day bucket (%s)", (timeRange, label) => {
    vi.stubEnv("TZ", zone)
    expect(new Date(datetime).getDate()).toBe(localDay)

    expect(labelFor(timeRange)).toBe(label)
  })

  it.each(["1h", "24h"])("shows the local time of an hour bucket (%s)", (timeRange) => {
    vi.stubEnv("TZ", zone)

    expect(labelFor(timeRange)).toBe(localHour)
  })
})
