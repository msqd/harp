type ApiError = Apps.Dashboard.ApiError;

/** A request the API did not answer with the data asked for. */
export class RequestError extends Error {
  constructor(
    /** `null` when no answer was received. */
    readonly status: number | null,
    /** The code of the error envelope, `null` when the answer carries none. */
    readonly code: ApiError["code"] | null,
    message: string,
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = "RequestError";
  }
}

/** An abort is the caller's own doing: it is passed through, anything else is a failure to reach the API. */
function unreachable(cause: unknown) {
  // By name: a DOMException is not an `Error` in every environment.
  if ((cause as Error | undefined)?.name === "AbortError") {
    return cause;
  }
  return new RequestError(null, null, "The API could not be reached.", { cause });
}

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function isEnvelope(body: unknown): body is ApiError {
  const { code, message } = (body ?? {}) as Partial<ApiError>;
  return typeof code === "string" && typeof message === "string";
}

/** The answer of a successful request, its body read by `read`; a `RequestError` otherwise. */
async function request<T>(url: string, init: RequestInit | undefined, read: (response: Response) => Promise<T>) {
  let response: Response;
  let error: unknown;
  let body: T | undefined;
  try {
    response = await fetch(url, init);
    if (response.ok) {
      body = await read(response);
    } else {
      error = parse(await response.text());
    }
  } catch (cause) {
    throw unreachable(cause);
  }
  if (!response.ok) {
    const { code, message } = isEnvelope(error)
      ? error
      : { code: null, message: `The API answered ${response.status}.` };
    throw new RequestError(response.status, code, message);
  }
  return { response, body: body as T };
}

/** The methods the API takes without a content type; it answers 415 to any other one not saying it is JSON. */
const SAFE_METHODS = ["GET", "HEAD", "OPTIONS"];

function asJson(init?: RequestInit) {
  if (SAFE_METHODS.includes((init?.method ?? "GET").toUpperCase())) {
    return init;
  }
  const headers = new Headers(init?.headers);
  if (!headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  return { ...init, headers };
}

export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const { response, body } = await request(url, asJson(init), async (answer) => parse(await answer.text()));
  if (body === undefined) {
    throw new RequestError(response.status, null, "The API answered something else than JSON.");
  }
  return body as T;
}

/** A stored body, whatever its format: the API answers it as recorded, not as JSON. */
export async function fetchBlob(url: string, init?: RequestInit) {
  const { response, body } = await request(url, init, (answer) => answer.arrayBuffer());
  return { content: body, contentType: response.headers.get("Content-Type") };
}

/** The query function of a JSON route: cancelling the query aborts the request. */
export function jsonQueryFn<T>(url: string) {
  return ({ signal }: { signal: AbortSignal }) => fetchJson<T>(url, { signal });
}
