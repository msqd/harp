import { test } from "vitest";

test("calls a route nothing mocks and ignores the outcome", async () => {
  await fetch("/api/not-mocked").catch(() => {});
});

// What a recorded route was not recorded with is refused, not answered with something else.
test.each([
  ["GET", "/api/transactions?page=3", undefined, undefined],
  ["PUT", "/api/system/proxy", "application/json", '{"endpoint":"search","action":"down","index":0}'],
  ["PUT", "/api/system/proxy", "application/json", "not json"],
  ["PUT", "/api/transactions/txBinary0000000000000000000/flags/favorite", "text/plain", undefined],
])("calls %s %s and ignores the outcome", async (method, url, type, body) => {
  await fetch(url, { method, body, headers: type ? { "Content-Type": type } : undefined }).catch(() => {});
});
