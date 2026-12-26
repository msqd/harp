import { HttpResponse } from "msw"

const envelope = (status: number, code: string, headers?: Record<string, string>) => () =>
  HttpResponse.json({ status, code, message: code }, { status, headers })

/** What the dashboard API, or whatever stands in front of it, answers instead of data. */
export const errorAnswers: Record<401 | 404 | 500 | "502 in HTML", () => Response> = {
  401: envelope(401, "unauthorized", { "WWW-Authenticate": 'Basic realm="Harp Dashboard"' }),
  404: envelope(404, "not_found"),
  500: envelope(500, "internal_error"),
  "502 in HTML": () =>
    new HttpResponse("<html>Bad gateway</html>", { status: 502, headers: { "Content-Type": "text/html" } }),
}
