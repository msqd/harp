import { BarChart, LineChart } from "echarts/charts"
import {
  DatasetComponent,
  GridComponent,
  TitleComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components"
import * as echarts from "echarts/core"
import { CanvasRenderer } from "echarts/renderers"
import ReactEChartsCore from "echarts-for-react/lib/core"

import { getTpdexRating } from "Components/Badges/constants.ts"
import { defaultEchartOptions } from "Settings"

import { tpdexPieces } from "./tpdexPieces.ts"

echarts.use([
  LineChart,
  BarChart,
  CanvasRenderer,
  GridComponent,
  TooltipComponent,
  TitleComponent,
  DatasetComponent,
  VisualMapComponent,
])

const tooltipFormatter = (params: { name: string; value?: number | null }[]) => {
  const tpdexSerie = params[0]
  let tooltipContent = `<strong>${tpdexSerie.name}</strong><br/>`
  if (tpdexSerie.value === undefined || tpdexSerie.value === null) {
    return `${tooltipContent}<small>No score</small>`
  }
  const rating = getTpdexRating(tpdexSerie.value)
  tooltipContent += `<small>Average TPDEX: ${tpdexSerie.value} (${rating.label})</small>`
  return tooltipContent
}

const tickFormatter = (tick: string) => {
  const date = new Date(tick)
  return date.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })
}

// The line shows no symbol, and it takes two neighbours to draw one: a scored hour between two without a score would
// not be seen at all.
const toPoints = (data: { value: number | null }[]) =>
  data.map(({ value }, i) =>
    value !== null && (data[i - 1]?.value ?? null) === null && (data[i + 1]?.value ?? null) === null
      ? { value, symbol: "circle", symbolSize: 6 }
      : { value },
  )

const SummaryPerformancesChart = ({ data }: { data: { value: number | null; datetime: string }[] }) => {
  const echartOptions = {
    ...defaultEchartOptions,
    grid: {
      ...defaultEchartOptions.grid,
      left: 8,
      right: 64,
      top: 64,
      bottom: 24,
    },
    xAxis: {
      type: "category",
      data: data.map((x) => tickFormatter(x.datetime)),
    },
    yAxis: {
      axisLabel: { show: false },
    },
    tooltip: {
      ...defaultEchartOptions.tooltip,
      formatter: tooltipFormatter,
    },
    series: [
      {
        data: toPoints(data),
        type: "line",
        smooth: true,
        symbol: "none",
        // else echarts skips the symbols of the hours whose label does not fit
        showAllSymbol: true,
        lineStyle: {
          width: 4,
        },
      },
    ],
    visualMap: {
      bottom: 4,
      right: 4,
      pieces: tpdexPieces(),
      outOfRange: {
        color: "#999",
      },
    },
  }
  return (
    <ReactEChartsCore
      echarts={echarts}
      option={echartOptions}
      notMerge={true}
      lazyUpdate={true}
      opts={{ height: 240, width: "auto" }}
    />
  )
}

export default SummaryPerformancesChart
