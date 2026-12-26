import urlJoin from "url-join"

/** An answer with an error status: its body is not the data asked for, whatever its format. */
export class ApiError extends Error {
  constructor(
    url: string,
    public readonly status: number,
  ) {
    super(`Request to ${url} failed (${status})`)
    this.name = "ApiError"
  }
}

export function useApi() {
  /**
   * Raw fetch wrapper, embedding authentication and common parameters into init. Rejects with an `ApiError` on an
   * error status, so that queries and mutations fail instead of taking the error body for data.
   *
   * @param path
   * @param init
   */
  async function _fetch(url: string, init?: RequestInit) {
    const target = urlJoin("/api/", url)
    const response = await fetch(target, {
      ...(init || {}),
    })
    if (!response.ok) throw new ApiError(target, response.status)
    return response
  }

  /**
   * State-changing requests always declare JSON: the API refuses anything else, which a cross-site form cannot send.
   */
  function _fetchJson(url: string, init: RequestInit | undefined, method: string) {
    const headers = new Headers(init?.headers)
    headers.set("Content-Type", "application/json")
    return _fetch(url, { ...(init || {}), method, headers })
  }

  /**
   * Wrapper for http get requests.
   *
   * @param url
   * @param init
   */
  function get(url: string, init?: RequestInit) {
    return _fetch(url, { ...(init || {}), method: "GET" })
  }

  /**
   * Wrapper for http post requests.
   *
   * @param url
   * @param init
   */
  function post(url: string, init?: RequestInit) {
    return _fetchJson(url, init, "POST")
  }

  /**
   * Wrapper for http delete requests.
   *
   * @param url
   * @param init
   */
  function del(url: string, init?: RequestInit) {
    return _fetchJson(url, init, "DELETE")
  }

  /**
   * Wrapper for http delete requests.
   *
   * @param url
   * @param init
   */
  function put(url: string, init?: RequestInit) {
    return _fetchJson(url, init, "PUT")
  }

  return {
    fetch: (url: string) => _fetch(url),
    get,
    post,
    del,
    put,
  }
}
