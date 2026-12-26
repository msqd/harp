import { HttpResponse, http } from "msw";
import { expect, test, vi } from "vitest";
import { server } from "../testing/server";
import { createQueryClient } from "./createQueryClient";
import { jsonQueryFn } from "./fetchJson";

const count = (status: number) => {
  const calls = { count: 0 };
  server.use(
    http.get("/api/thing", () => {
      calls.count += 1;
      return HttpResponse.json({ status, code: "internal_error", message: "No." }, { status });
    }),
  );
  return calls;
};

const attempt = () =>
  createQueryClient()
    .fetchQuery({ queryKey: ["thing"], queryFn: jsonQueryFn("/api/thing"), retryDelay: 0 })
    .catch(() => {});

test.each([400, 401, 403, 404, 499])("does not ask again when refused with a %i", async (status) => {
  const calls = count(status);

  await attempt();

  expect(calls.count).toBe(1);
});

test.each([500, 503])("asks three more times after a %i", async (status) => {
  const calls = count(status);

  await attempt();

  expect(calls.count).toBe(4);
});

test("asks three more times when the network fails", async () => {
  let calls = 0;
  server.use(
    http.get("/api/thing", () => {
      calls += 1;
      return HttpResponse.error();
    }),
  );

  await attempt();

  expect(calls).toBe(4);
});

test("cancelling a query aborts its request", async () => {
  const fetched = vi.spyOn(globalThis, "fetch");
  server.use(http.get("/api/thing", () => new Promise<never>(() => {})));
  const client = createQueryClient();
  const query = client.fetchQuery({ queryKey: ["thing"], queryFn: jsonQueryFn("/api/thing") }).catch(() => {});
  await vi.waitFor(() => expect(fetched).toHaveBeenCalled());

  await client.cancelQueries({ queryKey: ["thing"] });
  await query;

  expect(fetched.mock.calls[0][1]?.signal?.aborted).toBe(true);
});
