import { http } from "msw";
import routes from "./fixtures/routes";
import type { RouteName } from "./handlers";
import { server } from "./server";

/** Keeps the answers of a route back until the function it gives is called: each then is what it would have been. */
export function hold(route: RouteName) {
  let release = () => {};
  const released = new Promise<void>((resolve) => {
    release = resolve;
  });
  const { method, path } = routes[route];
  // Without an answer of its own, msw asks the next handler of the route.
  server.use(http[method](path, () => released));
  return release;
}
