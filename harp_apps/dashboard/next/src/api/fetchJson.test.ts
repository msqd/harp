import { HttpResponse, http } from "msw";
import { expect, test, vi } from "vitest";
import { server } from "../testing/server";
import { fetchJson, RequestError } from "./fetchJson";

const answer = (resolver: () => Response) => server.use(http.get("/api/thing", resolver));
const failure = () =>
  fetchJson("/api/thing").then(
    () => expect.unreachable("the request should have failed"),
    (error: unknown) => error,
  );

test("answers the parsed body", async () => {
  answer(() => HttpResponse.json({ count: 0 }));

  await expect(fetchJson("/api/thing")).resolves.toEqual({ count: 0 });
});

test.each([
  [401, "unauthorized", "Authentication required."],
  [404, "not_found", "Transaction not found."],
  [500, "internal_error", "Internal server error."],
] as const)("throws the status, code and message of the error envelope on %i", async (status, code, message) => {
  answer(() => HttpResponse.json({ status, code, message }, { status }));

  const error = await failure();

  expect(error).toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ status, code, message });
});

test.each([
  ["a text body", "<html>Bad gateway</html>"],
  ["an empty body", ""],
  ["JSON that is not the envelope", '{"detail":"nope"}'],
  ["a JSON null", "null"],
  ["a code and no message", '{"code":"internal_error"}'],
])("throws the status, without a code, on an error answer with %s", async (_, body) => {
  answer(() => new HttpResponse(body, { status: 502 }));

  const error = await failure();

  expect(error).toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ status: 502, code: null, message: "The API answered 502." });
});

/** The content type the API receives on a request made with `init`. */
async function sentContentType(init?: RequestInit) {
  let contentType: string | null | undefined;
  server.use(
    http.all("/api/thing", ({ request }) => {
      contentType = request.headers.get("Content-Type");
      return HttpResponse.json({});
    }),
  );
  // Only the request matters here: a HEAD is answered without a body, which is not JSON.
  await fetchJson("/api/thing", init).catch(() => undefined);
  return contentType;
}

test.each(["POST", "PUT", "PATCH", "DELETE"])("says a %s is JSON, as the API refuses it otherwise", async (method) => {
  await expect(sentContentType({ method })).resolves.toBe("application/json");
});

test.each([undefined, "GET", "get", "HEAD", "OPTIONS"])(
  "sends no content type on a safe request (%s)",
  async (method) => {
    await expect(sentContentType({ method })).resolves.toBeNull();
  },
);

test.each([
  ["Content-Type", { "Content-Type": "application/merge-patch+json" }],
  ["content-type", new Headers({ "content-type": "application/merge-patch+json" })],
])("leaves the content type a caller sets, as %s", async (_, headers) => {
  await expect(sentContentType({ method: "PATCH", headers })).resolves.toBe("application/merge-patch+json");
});

test.each([
  ["a text body", "<html>Login</html>"],
  ["an empty body", ""],
])("throws on a successful answer with %s", async (_, body) => {
  answer(() => new HttpResponse(body, { status: 200 }));

  const error = await failure();

  expect(error).toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ status: 200, code: null, message: "The API answered something else than JSON." });
});

test("throws without a status when the network fails", async () => {
  answer(() => HttpResponse.error());

  const error = await failure();

  expect(error).toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ status: null, code: null, message: "The API could not be reached." });
  expect((error as Error).cause).toBeInstanceOf(TypeError);
});

test("passes an abort through, as it is not a failure of the API", async () => {
  answer(() => HttpResponse.json({}));
  const controller = new AbortController();
  controller.abort();

  const error = await fetchJson("/api/thing", { signal: controller.signal }).catch((reason: unknown) => reason);

  expect(error).not.toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ name: "AbortError" });
});

test("passes an abort through while the body is being read", async () => {
  // msw does not carry an abort over to a mocked body: the answer of a browser whose read was aborted is faked.
  const response = new Response("{}");
  vi.spyOn(response, "text").mockRejectedValue(new DOMException("Aborted", "AbortError"));
  vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(response);

  const error = await failure();

  expect(error).not.toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ name: "AbortError" });
});
