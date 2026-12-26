import { expect, test } from "vitest";
import { fetchBlob, fetchJson } from "../api/fetchJson";
import routes from "./fixtures/routes";
import down from "./fixtures/system/proxy.put/success";
import notFound from "./fixtures/transactions/detail/not-found";
import selected from "./fixtures/transactions/filters/selected";
import flagged from "./fixtures/transactions/flag.put/success";
import emptyList from "./fixtures/transactions/list/empty";
import success from "./fixtures/transactions/list/success";
import { answer, ON_DEMAND, type RouteName, refused } from "./handlers";
import { server } from "./server";

const recorded = Object.entries(
  import.meta.glob<Recorded<unknown> | RecordedBlob>("./fixtures/*/*/*.ts", { eager: true, import: "default" }),
).filter(([path]) => !ON_DEMAND.includes(path.slice(path.lastIndexOf("/") + 1, -".ts".length)));

function send({ method, url, body }: RecordedRequest) {
  const headers = method === "GET" ? undefined : { "Content-Type": "application/json" };
  return fetch(url, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
}

/** The text of a recorded answer, as served. */
function served(fixture: Recorded<unknown> | RecordedBlob) {
  if ("body" in fixture) {
    return JSON.stringify(fixture.body);
  }
  return "text" in fixture
    ? fixture.text
    : new TextDecoder().decode(Uint8Array.from(atob(fixture.base64), (byte) => byte.charCodeAt(0)));
}

test.each(recorded)("answers the request recorded in %s as the API did", async (_, fixture) => {
  const response = await send(fixture.request);

  expect(response.status).toBe(fixture.status);
  expect(response.headers.get("Content-Type")).toBe(fixture.contentType);
  if ("body" in fixture) {
    expect(await response.json()).toEqual(fixture.body);
  } else if ("text" in fixture) {
    expect(await response.text()).toBe(fixture.text);
  } else {
    expect(btoa(String.fromCharCode(...new Uint8Array(await response.arrayBuffer())))).toBe(fixture.base64);
  }
});

// the API reads the media type alone
test("takes a JSON content type with a parameter, as the API does", async () => {
  const { request, body } = flagged;

  const response = await fetch(request.url, {
    method: request.method,
    headers: { "Content-Type": "Application/JSON; charset=utf-8" },
  });

  expect(await response.json()).toEqual(body);
});

test.each(["/api/transactions/", "/api/transactions?page=1"])("takes %s for the recorded list", async (url) => {
  expect(await fetchJson(url)).toEqual(success.body);
});

test("takes the query parameters of a recorded request in any order", async () => {
  const response = await fetch("/api/transactions/filters?tpdexmin=50&tag=env%3Astaging&status=5xx&endpoint=orders");

  expect(await response.json()).toEqual(selected.body);
});

test("takes the keys of a recorded body in any order", async () => {
  const { request, body } = down;
  const { endpoint, action, index } = request.body as Record<string, unknown>;

  const response = await send({ ...request, body: { index, action, endpoint } });

  expect(await response.json()).toEqual(body);
});

test.each([
  "/api/transactions?page=2&page=2",
  // the API reads the first one: the recorded second page would not be its answer
  "/api/transactions?page=1&page=2",
  "/api/overview?endpoint=orders&endpoint=orders",
])("refuses %s, a parameter sent twice that was not recorded so", async (url) => {
  await expect(fetch(url)).rejects.toThrow();

  expect(refused.splice(0)).toHaveLength(1);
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

const names = Object.keys(routes) as RouteName[];
const successes = new Map(
  recorded
    .filter(([path]) => path.endsWith("/success.ts"))
    .map(([path, fixture]) => [path.split("/").slice(2, -1).join("/") as RouteName, fixture]),
);
const pairs = names.flatMap((answered) =>
  names.filter((other) => other !== answered).map((other) => [answered, other]),
);

test.each(pairs)("a case of %s does not answer %s", async (answered, other) => {
  const fixture = successes.get(other) as Recorded<unknown> | RecordedBlob;
  server.use(answer(answered, "internal-error"));

  const response = await send(fixture.request);

  expect(response.status).toBe(200);
  expect(await response.text()).toBe(served(fixture));
});
