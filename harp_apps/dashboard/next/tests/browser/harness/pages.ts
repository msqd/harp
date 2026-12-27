import { matchRoutes, type RouteObject } from "react-router";
import type { State } from "./states";

/** What the route table does not say about a page. */
export interface Declaration {
  /** An address of the route, when its path has a parameter. */
  example?: string;
  /** The states of this page to check, on top of the loaded one and of those of every page. */
  states?: State[];
}

/**
 * Each route which may render at its full path, an index route at its parent's: a route with nothing under it, or with
 * an element of its own. A route comes before its children, so that an index route takes its address over. A layout
 * with no path has no address of its own, as for react-router.
 */
function addressed(table: RouteObject[], parent = ""): [string, RouteObject][] {
  return table.flatMap((route) => {
    const path = `${parent}/${route.path ?? ""}`.replace(/\/{2,}/g, "/").replace(/(.)\/$/, "$1");
    const renders = !route.children?.length || route.element || route.Component || route.lazy;
    const hasAddress = route.index || route.path !== undefined;
    return [
      ...(renders && hasAddress ? [[path, route] as [string, RouteObject]] : []),
      ...addressed(route.children ?? [], path),
    ];
  });
}

const HAS_PARAMETER = /[:*?]/;

/** Every page of the route table with the address it is opened at. Throws on one it does not know how to open. */
export function pagesOf(table: RouteObject[], declared: Record<string, Declaration>) {
  const routes = new Map(addressed(table));
  const gone = Object.keys(declared).find((route) => !routes.has(route));
  if (gone) {
    throw new Error(
      `"${gone}" is declared, and is no page of src/routes.tsx: rename or remove it in tests/browser/pages.ts.`,
    );
  }
  return [...routes].map(([route, object]) => {
    const { example, states = [] } = declared[route] ?? {};
    if (!example && HAS_PARAMETER.test(route)) {
      const suggestion = route.replace(/[:*].*/, "…");
      throw new Error(
        `No address to open ${route} with: add "${route}": { example: "${suggestion}" } to tests/browser/pages.ts.`,
      );
    }
    const path = example ?? route;
    // an example may well fit another route, or none but the 404 page
    if (matchRoutes(table, path)?.at(-1)?.route !== object) {
      throw new Error(`"${path}" does not open it: give ${route} another example in tests/browser/pages.ts.`);
    }
    return { route, path, states };
  });
}
