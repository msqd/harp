import { focusManager, type QueryKey, QueryObserver, skipToken } from "@tanstack/react-query";
import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createQueryClient } from "../api/createQueryClient";
import { RequestError } from "../api/fetchJson";
import { server } from "../testing/server";
import { blobKeys, blobQuery } from "./blobs";
import { overviewKeys } from "./overview";
import { systemKeys } from "./system";
import { transactionKeys } from "./transactions";

let client = createQueryClient();

beforeEach(() => {
  client = createQueryClient();
  client.mount();
});

afterEach(() => {
  client.unmount();
  focusManager.setFocused(undefined);
});

/** A query as a page observes it, counting how often its data is asked for. */
function observe(queryKey: QueryKey) {
  const queryFn = vi.fn(async () => "data");
  const observer = new QueryObserver(client, { queryKey, queryFn });
  return { queryFn, observer, unsubscribe: observer.subscribe(() => {}) };
}

async function comeBack() {
  focusManager.setFocused(false);
  focusManager.setFocused(true);
  await vi.waitFor(() => expect(client.isFetching()).toBe(0));
}

test.each([
  ["system", systemKeys.info(), 2],
  ["overview summary", overviewKeys.summary(), 1],
  ["overview history", overviewKeys.history({ timeRange: "24h" }), 1],
])("asks for %s data as often as it should when the window is focused again", async (_, queryKey, calls) => {
  const { queryFn } = observe(queryKey);
  await vi.waitFor(() => expect(client.isFetching()).toBe(0));

  await comeBack();

  expect(queryFn).toHaveBeenCalledTimes(calls);
});

test.each([
  ["system", systemKeys.info(), 2],
  ["blob", blobKeys.detail("abc"), 1],
])("asks for %s data again when observed anew", async (_, queryKey, calls) => {
  const first = observe(queryKey);
  await vi.waitFor(() => expect(client.isFetching()).toBe(0));
  first.unsubscribe();

  const second = observe(queryKey);
  await vi.waitFor(() => expect(client.isFetching()).toBe(0));

  expect(first.queryFn.mock.calls.length + second.queryFn.mock.calls.length).toBe(calls);
});

test.each([
  ["transaction list", transactionKeys.list("page=1"), transactionKeys.list("page=2"), "data"],
  ["transaction detail", transactionKeys.detail("a"), transactionKeys.detail("b"), undefined],
])("shows the previous data of a %s only where it should while the next one loads", async (_, before, after, shown) => {
  const { observer } = observe(before);
  await vi.waitFor(() => expect(client.isFetching()).toBe(0));

  observer.setOptions({ queryKey: after, queryFn: () => new Promise<string>(() => {}) });

  expect(observer.getCurrentResult().data).toBe(shown);
});

test.each([undefined, ""])("does not ask for a blob without an id (%j)", (id) => {
  expect(blobQuery(id).queryFn).toBe(skipToken);
});

test("answers the content of a blob with its type", async () => {
  server.use(
    http.get(
      "/api/blobs/:id",
      ({ params }) => new HttpResponse(`blob ${params.id}`, { headers: { "Content-Type": "text/plain" } }),
    ),
  );

  const blob = await client.fetchQuery(blobQuery("a/b"));

  // The id stays one path segment: the route would not match otherwise.
  expect(new TextDecoder().decode(blob.content)).toBe("blob a/b");
  expect(blob.contentType).toBe("text/plain");
});

test("fails on a missing blob instead of taking the error for its content", async () => {
  const status = 404;
  server.use(
    http.get("/api/blobs/:id", () =>
      HttpResponse.json({ status, code: "not_found", message: "Blob not found." }, { status }),
    ),
  );

  const error = await client.fetchQuery(blobQuery("abc")).catch((reason: unknown) => reason);

  expect(error).toBeInstanceOf(RequestError);
  expect(error).toMatchObject({ status, code: "not_found", message: "Blob not found." });
});

test("cancelling a blob query aborts its request", async () => {
  const fetched = vi.spyOn(globalThis, "fetch");
  server.use(http.get("/api/blobs/:id", () => new Promise<never>(() => {})));
  const query = client.fetchQuery(blobQuery("abc")).catch(() => {});
  await vi.waitFor(() => expect(fetched).toHaveBeenCalled());

  await client.cancelQueries({ queryKey: blobKeys.all });
  await query;

  expect(fetched.mock.calls[0][1]?.signal?.aborted).toBe(true);
});

test.each([
  [overviewKeys.all, [overviewKeys.summary(), overviewKeys.history({})]],
  [transactionKeys.all, [transactionKeys.list(""), transactionKeys.filters(""), transactionKeys.detail("a")]],
  [transactionKeys.lists(), [transactionKeys.list("page=2")]],
  [blobKeys.all, [blobKeys.detail("a")]],
  [
    systemKeys.all,
    [systemKeys.info(), systemKeys.proxy(), systemKeys.settings(), systemKeys.dependencies(), systemKeys.storage()],
  ],
])("the keys under %j are its domain's, each its own", (prefix, keys) => {
  for (const key of keys) {
    expect(key.slice(0, prefix.length)).toEqual(prefix);
  }
  expect(new Set(keys.map((key) => JSON.stringify(key))).size).toBe(keys.length);
});
