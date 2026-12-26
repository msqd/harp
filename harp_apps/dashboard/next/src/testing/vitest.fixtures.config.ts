import { defineConfig } from "vitest/config";
import base from "../../vite.config";

/** The project's own test set-up, pointed at the tests that must fail (see `unmocked.test.ts`). */
export default defineConfig({ ...base, test: { ...base.test, include: ["src/testing/**/*.fixture.ts"] } });
