import { cleanup } from "@testing-library/react";
import { afterAll, afterEach, beforeAll } from "vitest";
import { atWidth } from "./atWidth";
import { refused } from "./handlers";
import { server } from "./server";

const unmocked: string[] = [];

beforeAll(() => {
  atWidth(390);
  server.listen({ onUnhandledRequest: "error" });
  server.events.on("request:unhandled", ({ request }) => {
    unmocked.push(`${request.method} ${request.url}`);
  });
});

afterEach(() => {
  cleanup();
  atWidth(390);
  server.resetHandlers();
  // msw only rejects the fetch, which code handling errors swallows: the test itself has to fail.
  const requests = unmocked.splice(0);
  const unrecorded = refused.splice(0);
  const problems = [
    ...requests.map((request) => `Unmocked request: ${request}`),
    ...unrecorded.map((request) => `Unrecorded request: ${request}`),
  ];
  if (problems.length > 0) {
    throw new Error(problems.join("\n"));
  }
});

afterAll(() => server.close());
