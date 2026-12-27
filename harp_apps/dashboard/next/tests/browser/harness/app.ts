/**
 * The source of the application, read by the tests in Node through Vite (which `import.meta.glob` needs): the route
 * table, the client of its queries, and the msw handlers of the unit tests, which answer the browser too. Nothing of it reaches the build.
 */
import { resolve } from "node:path";
import { runnerImport } from "vite";

const root = resolve(import.meta.dirname, "../../..");

async function load<Module>(path: string) {
  const config = { root, configFile: false, logLevel: "error" } as const;
  return (await runnerImport<Module>(resolve(root, path), config)).module;
}

export const { routes } = await load<typeof import("../../../src/routes")>("src/routes.tsx");
export const recorded = await load<typeof import("../../../src/testing/handlers")>("src/testing/handlers.ts");
export const { createQueryClient } =
  await load<typeof import("../../../src/api/createQueryClient")>("src/api/createQueryClient.ts");
