// @vitest-environment node
import { resolveConfig } from "vite";
import { expect, test, vi } from "vitest";

test("only VITE_ variables reach the build", async () => {
  vi.stubEnv("VITE_PROBE", "public");
  vi.stubEnv("HARP_PROBE", "secret");

  const config = await resolveConfig({}, "build", "production");

  expect(config.env.VITE_PROBE).toBe("public");
  expect(JSON.stringify([config.env, config.define])).not.toContain("secret");
});
