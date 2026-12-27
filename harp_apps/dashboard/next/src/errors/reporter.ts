/** Sends one error. */
export type Send = (error: unknown) => void;

type Sentry = Pick<Apps.Dashboard.System, "version" | "sentry_dsn">;

/** Errors sent per load of the page: one in a loop would otherwise never stop. */
const LIMIT = 10;

/** What two occurrences of an error have in common. */
function identity(error: unknown) {
  try {
    return error instanceof Error ? `${error.name} ${error.message} ${error.stack}` : `${typeof error} ${error}`;
  } catch {
    return "undescribable";
  }
}

/**
 * Reports errors to Sentry when the instance has a DSN. What sends them is loaded then only, and the errors of before it
 * is ready wait for it. A failure to load or to send is silent: the page works as if there was no Sentry.
 */
export function createErrorReporter(load: () => Promise<{ createSender(dsn: string, version: string): Send }>) {
  const seen = new Set<string>();
  const waiting: unknown[] = [];
  let send: Send = (error) => waiting.push(error);
  let connected = false;

  function trySending(error: unknown) {
    try {
      send(error);
    } catch {
      // Reporting this one would be a loop.
    }
  }

  return {
    report(error: unknown) {
      const id = identity(error);
      if (seen.size < LIMIT && !seen.has(id)) {
        seen.add(id);
        trySending(error);
      }
    },

    /** Takes what the instance answers about itself, as often as it does: the first DSN is the one used. */
    connect({ sentry_dsn, version }: Sentry) {
      if (!sentry_dsn || connected) {
        return;
      }
      connected = true;
      load()
        .then(({ createSender }) => {
          send = createSender(sentry_dsn, version);
          waiting.splice(0).forEach(trySending);
        })
        .catch(() => {});
    },
  };
}

export type ErrorReporter = ReturnType<typeof createErrorReporter>;
