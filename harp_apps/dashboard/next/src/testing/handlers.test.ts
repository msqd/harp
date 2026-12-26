import { expect, test } from "vitest";
import { fetchBlob, fetchJson } from "../api/fetchJson";
import notFound from "./fixtures/transactions/detail/not-found";
import emptyList from "./fixtures/transactions/list/empty";
import success from "./fixtures/transactions/list/success";
import { answer } from "./handlers";
import { server } from "./server";

const recorded = Object.entries(
  import.meta.glob<Recorded<unknown> | RecordedBlob>("./fixtures/*/*/*.ts", { eager: true, import: "default" }),
).filter(([path]) => !/\/(empty|internal-error)\.ts$/.test(path));

function send({ method, url, body }: RecordedRequest) {
  const headers = method === "GET" ? undefined : { "Content-Type": "application/json" };
  return fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}

test.each(recorded)("answers the request recorded in %s as the API did", async (_, fixture) => {
  const response = await send(fixture.request);

  expect(response.status).toBe(fixture.status);
  expect(response.headers.get("Content-Type")).toBe(fixture.contentType);
  if ("body" in fixture) {
    expect(await response.json()).toEqual(fixture.body);
  }
});

test.each(["/api/transactions/", "/api/transactions?page=1"])("takes %s for the recorded list", async (url) => {
  expect(await fetchJson(url)).toEqual(success.body);
});

test("answers a stored body byte for byte, with its type", async () => {
  const binary = await fetchBlob("/api/blobs/c6fecedf92d7a0fe685b2e36b3c786136f79c63b");

  expect(binary.contentType).toBe("image/png");
  expect([...new Uint8Array(binary.content).slice(0, 4)]).toEqual([0x89, 0x50, 0x4e, 0x47]);
});

test("answers the case a test asks for, whatever the parameters", async () => {
  server.use(answer("transactions/list", "empty"));

  expect(await fetchJson("/api/transactions?page=3&status=5xx")).toEqual(emptyList.body);
});

test("answers the error a test asks for", async () => {
  server.use(answer("transactions/detail", "not-found"));

  const response = await fetch("/api/transactions/anything");

  expect(response.status).toBe(404);
  expect(await response.json()).toEqual(notFound.body);
});

test("says which cases a route has when asked for another one", () => {
  expect(() => answer("overview/summary", "nope")).toThrow(
    'No case "nope" for overview/summary: empty, internal-error, success.',
  );
});
