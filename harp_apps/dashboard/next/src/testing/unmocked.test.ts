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
  expect(run.stdout + run.stderr).toContain("Unmocked request: GET http://localhost:3000/api/not-mocked");
}, 30_000);
