import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { UpdateAvailable } from "./UpdateAvailable"

const pill = () => screen.getByRole("button", { name: /update available/i })

describe("UpdateAvailable", () => {
  it("renders nothing when no version is newer", () => {
    const { container } = render(<UpdateAvailable />)
    expect(container).toBeEmptyDOMElement()
  })

  it("names the newer version in the pill for assistive technology", () => {
    render(<UpdateAvailable latestPatch="0.14.1" />)
    expect(pill()).toHaveAccessibleName("Update available: 0.14.1")
    expect(pill().tagName).toBe("BUTTON")
    expect(screen.queryByRole("link")).not.toBeInTheDocument()
  })

  it("links the release notes of a newer patch once opened", () => {
    render(<UpdateAvailable latestPatch="0.14.1" />)
    fireEvent.click(pill())
    expect(screen.getByRole("link", { name: /0\.14\.1/ })).toHaveAttribute(
      "href",
      "https://docs.harp-project.net/en/stable/changelogs/0.14.1.html",
    )
  })

  it("links both the patch and the newer release", () => {
    render(<UpdateAvailable latestPatch="0.14.1" latest="0.15.0" />)
    expect(pill()).toHaveAccessibleName("Update available: 0.14.1, 0.15.0")
    fireEvent.click(pill())
    expect(screen.getAllByRole("link")).toHaveLength(2)
    expect(screen.getByRole("link", { name: /0\.15\.0/ })).toHaveAttribute(
      "href",
      "https://docs.harp-project.net/en/stable/changelogs/0.15.0.html",
    )
  })

  it("lists a version once when patch and latest are the same", () => {
    render(<UpdateAvailable latestPatch="0.15.0" latest="0.15.0" />)
    fireEvent.click(pill())
    expect(screen.getAllByRole("link")).toHaveLength(1)
  })
})
