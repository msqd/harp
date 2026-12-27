import { HttpResponse, http } from "msw";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { RequestError } from "../api/fetchJson";
import { server } from "../testing/server";
import { createSender } from "./sentry";

/** What Sentry received. */
const requests: { request: Request; body: string }[] = [];

const receive = (answer: () => Response) =>
  server.use(
    http.post("https://sentry.example.com/*", async ({ request }) => {
      requests.push({ request, body: await request.clone().text() });
      return answer();
    }),
  );

beforeEach(() => receive(() => HttpResponse.json({})));

afterEach(() => {
  requests.length = 0;
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

const origin = window.location.origin;

function thrown(error: Error, stack: string) {
  error.stack = stack;
  return error;
}

/** The envelope sent for an error: its header, the header of its one item, and the event. */
async function sent(error: unknown) {
  createSender("https://key@sentry.example.com/prefix/1", "1.2.3")(error);
  await vi.waitFor(() => expect(requests).toHaveLength(1));
  const lines = requests[0].body.split("\n").filter(Boolean);
  expect(lines).toHaveLength(3);
  return lines.map((line) => JSON.parse(line));
}

const exception = async (error: unknown) => (await sent(error))[2].exception.values[0];

test("sends the type of the error, its stack and the version, and nothing else", async () => {
  // What the page knows and Sentry must not.
  window.history.replaceState(null, "", "/next/transactions/2fTxSecretId?search=customer");
  document.title = "customer";

  const error = thrown(
    new TypeError("Cannot read properties of undefined (reading 'customer')"),
    [
      "TypeError: Cannot read properties of undefined (reading 'customer')",
      `    at Page (${origin}/next/assets/index-abc.js:10:20)`,
      `    at render (${origin}/next/assets/react-def.js?customer:1:2)`,
      "    at Array.map (<anonymous>)",
      `    at inline (${origin}/next/transactions/2fTxSecretId:3:4)`,
      "    at extension (chrome-extension://abcdef/content.js:5:6)",
    ].join("\n"),
  );
  const [header, item, event] = await sent(error);

  expect(item).toEqual({ type: "event" });
  expect(header).toEqual({
    event_id: expect.stringMatching(/^[0-9a-f]{32}$/),
    sent_at: expect.any(String),
    sdk: { name: "sentry.javascript.browser", version: expect.any(String) },
  });
  expect(event).toEqual({
    event_id: header.event_id,
    timestamp: expect.any(Number),
    platform: "javascript",
    level: "error",
    environment: "production",
    release: "harp-proxy@1.2.3",
    sdk: {
      ...header.sdk,
      integrations: [],
      packages: [{ name: "npm:@sentry/browser", version: header.sdk.version }],
      settings: { infer_ip: "never" },
    },
    exception: {
      values: [
        {
          type: "TypeError",
          value: "Cannot read properties of undefined",
          stacktrace: {
            frames: [
              { filename: "/next/assets/react-def.js", function: "render", lineno: 1, colno: 2, in_app: true },
              { filename: "/next/assets/index-abc.js", function: "Page", lineno: 10, colno: 20, in_app: true },
            ],
          },
        },
      ],
    },
  });
  expect(requests[0].request.url + requests[0].body).not.toMatch(/customer|2fTxSecretId/);
});

test("goes to the host of the DSN, without credentials nor the address of the page", async () => {
  await sent(new Error("any"));

  const { url, method, credentials, referrerPolicy } = requests[0].request;
  expect(url).toMatch(/^https:\/\/sentry\.example\.com\/prefix\/api\/1\/envelope\/\?/);
  expect(new URL(url).searchParams.get("sentry_key")).toBe("key");
  expect({ method, credentials, referrerPolicy }).toEqual({
    method: "POST",
    credentials: "omit",
    referrerPolicy: "no-referrer",
  });
});

test.each([
  ["the answer of the API", new RequestError(500, null, "customer", { cause: new Error("customer") })],
  ["a body which is no JSON", new SyntaxError(`Unexpected token 'c', "customer" is not valid JSON`)],
  ["the value of an operand", new TypeError("Cannot use 'in' operator to search for 'a' in customer")],
  [
    "an argument of React",
    new Error("Minified React error #31; visit https://react.dev/errors/31?args[]=customer for the full message"),
  ],
  ["lines like the ones of a stack", new Error(`x\n    at customer (${origin}/next/assets/a.js:1:1)`)],
  ["a name of its own", Object.assign(new Error("x"), { name: "customer 42" })],
])("a message can quote %s: it is not sent", async (_, error) => {
  await sent(error);

  expect(requests[0].request.url + requests[0].body).not.toContain("customer");
});

test("keeps the number of a React error, which says what is wrong", async () => {
  const error = new Error("Minified React error #31; visit https://react.dev/errors/31?args[]=x for the full message");

  expect((await exception(error)).value).toBe("Minified React error #31");
});

test("reads the stack of a browser which does not repeat the message in it", async () => {
  const error = thrown(new Error("a"), `Page@${origin}/next/assets/index-abc.js:10:20\n`);

  expect((await exception(error)).stacktrace.frames).toEqual([
    { filename: "/next/assets/index-abc.js", function: "Page", lineno: 10, colno: 20, in_app: true },
  ]);
});

/** What Chromium writes: the error as it was built, then one line per frame. */
const chromiumStack = (built: string) => `${built}\n    at Page (${origin}/next/assets/index-abc.js:10:20)`;

/** A line of a message which reads as a frame. */
const likeAFrame = `\n    at customer (${origin}/next/assets/a.js:1:1)`;

test.each([
  ["changed since it was built", new Error("other"), `Error: x${likeAFrame}`],
  ["that of an error with no name", Object.assign(new Error(`x${likeAFrame}`), { name: "" }), `x${likeAFrame}`],
  ["emptied since it was built", new Error(""), `Error: x${likeAFrame}`],
  ["cut down to a part of it", new Error("x"), `Error: x y${likeAFrame}`],
])("sends no frame of a stack whose message cannot be told apart: %s", async (_, error, built) => {
  expect((await exception(thrown(error, chromiumStack(built)))).stacktrace.frames).toEqual([]);
  expect(requests[0].body).not.toContain("customer");
});

test.each([
  ["renamed since it was built", Object.assign(new Error("a"), { name: "RequestError" }), "Error: a"],
  ["with no message", new TypeError(), "TypeError"],
  ["whose message ends a line", new Error("a\n"), "Error: a\n"],
])("keeps the frames of an error %s", async (_, error, built) => {
  expect((await exception(thrown(error, chromiumStack(built)))).stacktrace.frames).toEqual([
    { filename: "/next/assets/index-abc.js", function: "Page", lineno: 10, colno: 20, in_app: true },
  ]);
});

test.each(["customer", null, undefined, { customer: 1 }, Object.create(null)])(
  "says something else than an error was thrown, not what",
  async (value) => {
    expect(await exception(value)).toEqual({ type: "NotAnError" });
    expect(requests[0].request.url + requests[0].body).not.toContain("customer");
  },
);

test("a Sentry which cannot be reached is not asked again, and does not fail the page", async () => {
  receive(() => HttpResponse.error());
  const send = createSender("https://key@sentry.example.com/1", "1.2.3");

  send(new Error("any"));
  await vi.waitFor(() => expect(requests).not.toHaveLength(0));
  await new Promise((resolve) => setTimeout(resolve, 50));

  expect(requests).toHaveLength(1);
});

test("tells Sentry nothing of what it could not send, when the page is left", async () => {
  receive(() => HttpResponse.error());
  createSender("https://key@sentry.example.com/1", "1.2.3")(new Error("any"));
  await vi.waitFor(() => expect(requests).not.toHaveLength(0));
  await new Promise((resolve) => setTimeout(resolve, 50));

  vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  document.dispatchEvent(new Event("visibilitychange"));
  await new Promise((resolve) => setTimeout(resolve, 50));

  expect(requests).toHaveLength(1);
});
