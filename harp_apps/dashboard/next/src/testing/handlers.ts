/**
 * msw handlers serving what the API answered to `test_recorded_fixtures.py`, one file per route and case under
 * `fixtures/`.
 *
 * By default a handler answers the requests recorded on the seeded dataset, each with its own answer, and refuses any
 * other one: the test fails rather than being given the answer to something else. Query parameters and the body of a
 * state-changing request are compared to the recorded ones, a parameter at its default value counting as absent.
 * `answer(route, case)` answers one case whatever the request says.
 */
import { HttpResponse, http } from "msw";
import routes from "./fixtures/routes";

export type RouteName = keyof typeof routes;
type Fixture = Recorded<unknown> | RecordedBlob;

const files = import.meta.glob<Fixture>("./fixtures/*/*/*.ts", { eager: true, import: "default" });

/**
 * Cases the seeded dataset does not answer by itself, or whose request `success` answers: a test asks for them.
 */
export const ON_DEMAND = [
  "empty",
  "hostile",
  "internal-error",
  "anonymous",
  "never-checked",
  "patch-only",
  "production",
  "release-only",
  "sentry",
  "shed-apart",
  "up-to-date",
  "update-disabled",
];

/** The requests refused since `setup.ts` last looked. */
export const refused: string[] = [];

function casesOf(route: RouteName) {
  const prefix = `./fixtures/${route}/`;
  return new Map(
    Object.entries(files)
      .filter(([path]) => path.startsWith(prefix))
      .map(([path, fixture]) => [path.slice(prefix.length, -".ts".length), fixture]),
  );
}

/** What tells two requests of a route apart. */
function identity(route: RouteName, url: string, body: unknown) {
  const { pathname, searchParams } = new URL(url, "http://recorded.invalid");
  const defaults: Record<string, string> = routes[route].defaults;
  // sent twice, it is not at its default: the API reads one of the two values
  const query = [...searchParams].filter(
    ([name, value]) => defaults[name] !== value || searchParams.getAll(name).length > 1,
  );
  return JSON.stringify([pathname.replace(/\/$/, ""), query.sort(), sorted(body)]);
}

/** The body as sent, when it is no JSON: it then matches no recorded one. */
function parsed(text: string): unknown {
  if (!text) {
    return undefined;
  }
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function sorted(body: unknown): unknown {
  return body && typeof body === "object" ? Object.entries(body).sort() : body;
}

function respond(fixture: Fixture) {
  const init = { status: fixture.status, headers: { "Content-Type": fixture.contentType } };
  if ("body" in fixture) {
    return new HttpResponse(JSON.stringify(fixture.body), init);
  }
  if ("text" in fixture) {
    return new HttpResponse(fixture.text, init);
  }
  return new HttpResponse(
    Uint8Array.from(atob(fixture.base64), (byte) => byte.charCodeAt(0)),
    init,
  );
}

function refuse(request: Request, why: string) {
  refused.push(`${request.method} ${request.url}${why}`);
  return HttpResponse.error();
}

/** The paths with no parameter first: `/api/transactions/:id` would take `/api/transactions/filters` too. */
const byPrecedence = (Object.keys(routes) as RouteName[]).sort(
  (a, b) => Number(routes[a].path.includes(":")) - Number(routes[b].path.includes(":")),
);

/** The route a request is of, among those its path fits. */
function routeOf({ method, url }: Request) {
  const { pathname } = new URL(url);
  return byPrecedence.find(
    (route) =>
      routes[route].method === method.toLowerCase() &&
      new RegExp(`^${routes[route].path.replace(/:\w+/g, "[^/]+")}/?$`).test(pathname),
  );
}

function handler(route: RouteName, pick: (request: Request) => Promise<Fixture | undefined>) {
  const { method, path } = routes[route];
  return http[method](path, async ({ request }) => {
    // the path of another route fits this one too: left to its handler
    if (routeOf(request) !== route) {
      return undefined;
    }
    // as the API, which refuses a state-changing request that does not say it is JSON
    const mediaType = request.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase();
    if (method !== "get" && mediaType !== "application/json") {
      return refuse(request, " without the JSON content type the API requires");
    }
    const fixture = await pick(request);
    return fixture ? respond(fixture) : refuse(request, advice(route));
  });
}

function recordedHandler(route: RouteName) {
  const recorded = new Map(
    [...casesOf(route)]
      .filter(([name]) => !ON_DEMAND.includes(name))
      .map(([, fixture]) => [identity(route, fixture.request.url, fixture.request.body), fixture]),
  );
  return handler(route, async (request) => {
    return recorded.get(identity(route, request.url, parsed(await request.clone().text())));
  });
}

/** What to do about a request no case was recorded with. */
function advice(route: RouteName) {
  const requests = [...casesOf(route)]
    .filter(([name]) => !ON_DEMAND.includes(name))
    .map(([, { request }]) =>
      [request.method, request.url, ...(request.body ? [JSON.stringify(request.body)] : [])].join(" "),
    );
  return (
    `\n  ${route} was recorded for ${requests.sort().join(", ")}. Send one of these, ` +
    `have the route answer a case with server.use(answer("${route}", "<case>")), ` +
    "or add a case to test_recorded_fixtures.py and run `make fixtures`."
  );
}

/**
 * One route answering one of its cases, whatever the parameters and the body of its requests:
 * `server.use(answer("transactions/list", "empty"))`.
 */
export function answer(route: RouteName, name: string) {
  const cases = casesOf(route);
  const fixture = cases.get(name);
  if (!fixture) {
    throw new Error(`No case "${name}" for ${route}: ${[...cases.keys()].sort().join(", ")}.`);
  }
  return handler(route, async () => fixture);
}

export const handlers = byPrecedence.map(recordedHandler);
