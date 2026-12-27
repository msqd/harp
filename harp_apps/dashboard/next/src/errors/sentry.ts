/**
 * The only module which holds Sentry's SDK, loaded by `reporter.ts` when the instance has a DSN.
 *
 * The SDK is used as a transport: a client of its own, without `Sentry.init` nor any integration, watches nothing on the
 * page. The event is written here, field by field, so that nothing is sent because the SDK, or its next version,
 * collects it. "What the dashboard sends" in `docs/apps/contrib/sentry/index.rst` lists it: change both together.
 */
import {
  BrowserClient,
  defaultStackParser,
  type Exception,
  type ExhaustiveDataCollection,
  makeFetchTransport,
} from "@sentry/browser";
import type { Send } from "./reporter";

const NOTHING = {
  userInfo: false,
  cookies: false,
  httpHeaders: { request: false, response: false },
  httpBodies: [],
  urlQueryParams: false,
  graphQL: { document: false, variables: false },
  genAI: { inputs: false, outputs: false },
  mcp: { inputs: false, outputs: false },
  databaseQueryData: false,
  queues: false,
  stackFrameVariables: false,
  frameContextLines: 0,
} satisfies ExhaustiveDataCollection;

/** The beginnings of messages which are always the same text: any other part can quote what the API answered. */
const FIXED_MESSAGE = /^(Minified React error #\d+|Cannot read properties of (undefined|null))/;

/** The path of a script of the dashboard; nothing for the page itself, whose address says what is looked at. */
function scriptPath(address = "") {
  const url = URL.parse(address);
  return url?.origin === window.location.origin && /\.[jt]sx?$/.test(url.pathname) ? url.pathname : undefined;
}

function framesOf({ message, stack = "" }: Error) {
  // Chromium repeats the message first, whose own lines could be read as frames.
  const repeated = message ? stack.indexOf(`: ${message}`) : -1;
  const own = repeated === -1 ? stack : stack.slice(repeated + message.length + 2);
  return defaultStackParser(own).flatMap(({ filename, function: name, lineno, colno }) => {
    const path = scriptPath(filename);
    return path ? [{ filename: path, function: name, lineno, colno, in_app: true }] : [];
  });
}

function describe(error: unknown): Exception {
  if (!(error instanceof Error)) {
    return { type: "NotAnError" };
  }
  return {
    type: /^\w+$/.test(error.name) ? error.name : "Error",
    value: error.message.match(FIXED_MESSAGE)?.[0],
    stacktrace: { frames: framesOf(error) },
  };
}

export function createSender(dsn: string, version: string): Send {
  const client = new BrowserClient({
    dsn,
    release: `harp-proxy@${version}`,
    integrations: [],
    dataCollection: NOTHING,
    sendClientReports: false,
    // The ids of a trace, which the SDK adds to every event.
    beforeSend: ({ contexts: _contexts, sdkProcessingMetadata: _metadata, ...event }) => event,
    stackParser: defaultStackParser,
    transport: makeFetchTransport,
    transportOptions: { fetchOptions: { credentials: "omit", referrerPolicy: "no-referrer" } },
  });
  client.init();
  return (error) => {
    client.captureEvent({ level: "error", exception: { values: [describe(error)] } });
  };
}
