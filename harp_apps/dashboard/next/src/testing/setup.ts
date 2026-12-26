import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { server } from "./server";

const unmocked: string[] = [];

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
  server.events.on("request:unhandled", ({ request }) => {
    unmocked.push(`${request.method} ${request.url}`);
  });
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  // msw only rejects the fetch, which code handling errors swallows: the test itself has to fail.
  const requests = unmocked.splice(0);
  if (requests.length > 0) {
    throw new Error(`Unmocked request: ${requests.join(", ")}`);
  }
});

afterAll(() => server.close());
