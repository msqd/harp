import { http, HttpResponse } from "msw"
import { MemoryRouter } from "react-router"
import { describe, expect, it } from "vitest"

import { server } from "tests/mocks/node"
import { renderWithClient } from "tests/utils"

import { default as Layout } from "./Layout"

it("renders the title and data when the query is successful", async () => {
  const navigationItems = [
    { label: "Overview", to: "/", exact: true },
    { label: "Transactions", to: "/transactions" },
    { label: "System", to: "/system" },
  ]
  const result = renderWithClient(
    <MemoryRouter>
      <Layout title="Harp EA" navigationItems={navigationItems} />
    </MemoryRouter>,
  )

  await result.findByText("v.test version")
  expect(result.container).toMatchSnapshot()
})

const renderLayout = () =>
  renderWithClient(
    <MemoryRouter>
      <Layout navigationItems={[]} />
    </MemoryRouter>,
  )

it("warns about development-only settings in use", async () => {
  server.use(
    http.get("/api/system", () =>
      HttpResponse.json({
        version: "test version",
        revision: "test revision",
        development_only_settings: [{ name: "storage.url", message: "use PostgreSQL in production." }],
      }),
    ),
  )
  const result = renderLayout()

  await result.findByText("v.test version")
  // One pill at the right end of the bar below `md`, one right of the user block from `md` up; CSS shows one.
  const pills = result.getAllByRole("button", { name: /development-only settings in use: 1/i })
  expect(pills).toHaveLength(2)
  expect(pills.filter((pill) => pill.parentElement?.classList.contains("hidden"))).toHaveLength(1)
  expect(pills.some((pill) => pill.closest(".md\\:hidden"))).toBe(true)
})

it("shows no warning when no development-only setting is in use", async () => {
  server.use(
    http.get("/api/system", () =>
      HttpResponse.json({ version: "test version", revision: "test revision", development_only_settings: [] }),
    ),
  )
  const result = renderLayout()

  await result.findByText("v.test version")
  expect(result.queryByRole("button", { name: /development-only settings/i })).not.toBeInTheDocument()
})

const systemWithUpdate = (update?: Record<string, unknown>) =>
  server.use(http.get("/api/system", () => HttpResponse.json({ version: "0.14.0", revision: "test revision", update })))
const updatePills = (result: ReturnType<typeof renderLayout>) =>
  result.queryAllByRole("button", { name: /update available/i })
const checked = { enabled: true, current: "0.14.0", checked_at: "2026-12-20T10:00:00+00:00" }

describe("update notice", () => {
  it.each([
    ["a newer patch", { latest_patch: "0.14.1", latest: null }, "0.14.1"],
    ["a newer release", { latest_patch: null, latest: "0.15.0" }, "0.15.0"],
    ["both", { latest_patch: "0.14.1", latest: "0.15.0" }, "0.14.1, 0.15.0"],
  ])("shows the version to update to for %s, and keeps the running version", async (_case, versions, named) => {
    systemWithUpdate({ ...checked, ...versions })
    const result = renderLayout()

    await result.findByText("v.0.14.0")
    // One pill at the right end of the bar below `md`, one next to the version from `md` up; CSS shows one.
    const pills = updatePills(result)
    expect(pills).toHaveLength(2)
    pills.forEach((pill) => expect(pill).toHaveAccessibleName(`Update available: ${named}`))
    expect(pills.filter((pill) => pill.parentElement?.classList.contains("hidden"))).toHaveLength(1)
  })

  it.each([
    ["nothing is newer", { ...checked, latest_patch: null, latest: null }],
    ["the check is disabled", { ...checked, enabled: false, latest_patch: "0.14.1", latest: "0.15.0" }],
    ["the answer has no update", undefined],
  ])("shows no notice when %s", async (_case, update) => {
    systemWithUpdate(update)
    const result = renderLayout()

    await result.findByText("v.0.14.0")
    expect(updatePills(result)).toHaveLength(0)
  })

  it("renders as before when the API call fails", async () => {
    server.use(http.get("/api/system", () => HttpResponse.json({}, { status: 500 })))
    const result = renderLayout()

    await result.findByRole("img", { name: "HARP" })
    expect(updatePills(result)).toHaveLength(0)
  })
})
