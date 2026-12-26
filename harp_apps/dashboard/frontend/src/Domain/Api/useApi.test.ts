import { afterEach, describe, expect, it, vi } from "vitest"

import { ApiError, useApi } from "./useApi"

function stubFetch() {
  const fetchMock = vi.fn().mockResolvedValue(new Response("{}"))
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

function sentContentType(fetchMock: ReturnType<typeof stubFetch>) {
  return new Headers((fetchMock.mock.calls[0][1] as RequestInit).headers).get("Content-Type")
}

describe("useApi", () => {
  afterEach(() => vi.unstubAllGlobals())

  it.each(["put", "post", "del"] as const)("%s declares a JSON body, even without one", async (verb) => {
    const fetchMock = stubFetch()

    await useApi()[verb]("/transactions/1/flags/favorite")

    expect(sentContentType(fetchMock)).toBe("application/json")
  })

  it("keeps the other headers the caller passes", async () => {
    const fetchMock = stubFetch()

    await useApi().put("/system/proxy", { headers: { "X-Test": "1" }, body: "{}" })

    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect(new Headers(init.headers).get("X-Test")).toBe("1")
    expect(init.method).toBe("PUT")
  })

  it("leaves reads alone", async () => {
    const fetchMock = stubFetch()

    await useApi().get("/system")

    expect(sentContentType(fetchMock)).toBeNull()
  })
})

describe("useApi on an error status", () => {
  afterEach(() => vi.unstubAllGlobals())

  it.each(["fetch", "get", "post", "put", "del"] as const)("%s rejects with the status", async (verb) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html></html>", { status: 502 })))

    const answer = useApi()[verb]("/system")

    await expect(answer).rejects.toBeInstanceOf(ApiError)
    await expect(answer).rejects.toMatchObject({ status: 502, message: "Request to /api/system failed (502)" })
  })
})
