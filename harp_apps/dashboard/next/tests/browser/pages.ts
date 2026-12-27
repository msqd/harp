/**
 * What `pages.spec.ts` needs beyond the route table: `src/routes.tsx` alone says which pages exist. Every page is
 * checked loaded and with what the shell shows (menu, dialog, API failing).
 *
 * An address for a route with a parameter, and the states of a page, one per line:
 *
 *   "/things/:id": { example: "/things/42", states: [recordedAs("no thing", ["things/detail", "not-found"])] },
 */
import type { Exception } from "./harness/accessibility";
import type { Declaration } from "./harness/pages";
import { recordedAs } from "./harness/states";

export const pages: Record<string, Declaration> = {
  "/transactions": {
    states: [
      recordedAs("not signed in", ["system/info", "anonymous"]),
      recordedAs("failed list", ["transactions/list", "internal-error"]),
      recordedAs("no transactions", ["transactions/list", "empty"]),
    ],
  },
  "/*": { example: "/nowhere" },
};

/** Violations left there for now, each with its issue. Fix rather than add to it. */
export const exceptions: Exception[] = [];
