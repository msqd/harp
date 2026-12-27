// @vitest-environment node
import { spawnSync } from "node:child_process";
import { expect, test } from "vitest";

test("a test calling an unmocked route fails, even when it swallows the error", () => {
  const run = spawnSync(
    process.execPath,
    ["node_modules/vitest/vitest.mjs", "run", "--config", "src/testing/vitest.fixtures.config.ts"],
    { encoding: "utf8", env: { ...process.env, NO_COLOR: "1" } },
  );

  expect(run.status).toBe(1);
  const output = run.stdout + run.stderr;
  expect(output).toContain("Unmocked request: GET http://localhost:3000/api/not-mocked");
  expect(output).toContain("Unrecorded request: GET http://localhost:3000/api/transactions?page=3");
  // what to do about it
  expect(output).toContain(
    'transactions/list was recorded for GET /api/transactions, GET /api/transactions?page=2, GET /api/transactions?page=2&cursor=000000000000000000000000000, GET /api/transactions?page=2&cursor=txSuccess000000000000000000, GET /api/transactions?page=5&search=zzz, GET /api/transactions?page=9, GET /api/transactions?page=nope, GET /api/transactions?search=nostore, GET /api/transactions?search=zzz. Send one of these, have the route answer a case with server.use(answer("transactions/list", "<case>")), or add a case to test_recorded_fixtures.py and run `make fixtures`.',
  );
  expect(output).toContain('PUT /api/system/proxy {"endpoint":"orders","action":"down","index":0}');
  expect(output).toContain("Unrecorded request: PUT http://localhost:3000/api/system/proxy");
  expect(output).toContain("without the JSON content type the API requires");
  expect(output).toContain("5 failed");
}, 30_000);
