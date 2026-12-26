import { render } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import SummaryPerformancesChart from "./SummaryPerformancesChart.tsx"

interface Point {
  value: number | null
  symbol?: string
}

interface Option {
  series: { data: Point[] }[]
  tooltip: { formatter: (params: { name: string; value?: number | null }[]) => string }
}

const chart = vi.hoisted(() => ({ option: undefined as unknown }))

vi.mock("echarts-for-react/lib/core", () => ({
  default: ({ option }: { option: unknown }) => {
    chart.option = option
    return null
  },
}))

const optionFor = (values: (number | null)[]) => {
  render(<SummaryPerformancesChart data={values.map((value) => ({ value, datetime: "2026-03-01T00:00:00+00:00" }))} />)
  return chart.option as Option
}

describe("SummaryPerformancesChart", () => {
  it.each([null, undefined])("tells an hour without a score (%s) from a grade", (value) => {
    const tooltip = optionFor([null]).tooltip.formatter([{ name: "10:00", value }])

    expect(tooltip).toContain("No score")
    expect(tooltip).not.toContain("(G)")
  })

  it("grades a score of zero", () => {
    expect(optionFor([0]).tooltip.formatter([{ name: "10:00", value: 0 }])).toContain("Average TPDEX: 0 (G)")
  })

  it("draws a point for a scored hour that no line reaches", () => {
    const { data } = optionFor([0, null, 90, 80, null, 70]).series[0]

    expect(data.map((point) => point.value)).toEqual([0, null, 90, 80, null, 70])
    expect(data.map((point) => point.symbol === "circle")).toEqual([true, false, false, false, false, true])
  })
})
