import { test } from "vitest";

test("calls a route nothing mocks and ignores the outcome", async () => {
  await fetch("/api/not-mocked").catch(() => {});
});
