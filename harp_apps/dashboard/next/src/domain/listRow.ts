import type { Transaction } from "@msqd/lydia/Models";

const summaryOf = ({ messages }: Apps.Dashboard.Transaction, kind: string) =>
  messages.find((message) => message.kind === kind)?.summary;

/** Why a message is not there: a rule asked for it, or the storage dropped it. */
function missing({ markers }: Apps.Dashboard.Transaction, kind: "request" | "response") {
  const name = kind === "request" ? "Request" : "Response";
  if (markers.includes(`skip-${kind}-storage`)) {
    return `${name} not stored`;
  }
  return markers.includes("shed-messages") ? `${name} shed under load` : undefined;
}

/**
 * What stands for the request: its path, followed by why there is no response status, or by why the path itself is
 * missing. lydia 0.13.0 has no other place in a row for a reason.
 */
function requestText(transaction: Apps.Dashboard.Transaction) {
  const request = summaryOf(transaction, "request");
  const response = summaryOf(transaction, "response");
  const error = summaryOf(transaction, "error");

  if (transaction.markers.includes("shed-messages") && !request && !response) {
    return "Messages shed under load";
  }
  const path = request?.split(" ")[1] ?? missing(transaction, "request");
  const note = error ?? (response ? undefined : missing(transaction, "response"));

  return [path, note].filter(Boolean).join(" · ") || "No request recorded";
}

function cacheStatus({ cached, no_cache }: Apps.Dashboard.Transaction["extras"]) {
  if (cached) {
    return "hit";
  }
  return no_cache ? "bypass" : undefined;
}

/** A transaction of the API as lydia lists it. */
export function listRow(transaction: Apps.Dashboard.Transaction): Transaction {
  const { extras, markers } = transaction;
  const statusCode = summaryOf(transaction, "response")?.split(" ")[1];

  return {
    id: transaction.id,
    method: String(extras.method ?? ""),
    url: requestText(transaction),
    apiName: transaction.endpoint,
    status: markers.includes("abandoned") ? "Abandoned" : "Successful",
    statusCode: statusCode ? Number(statusCode) : null,
    timestamp: transaction.started_at,
    responseTime: transaction.elapsed,
    tpdex: transaction.tpdex,
    cacheStatus: cacheStatus(extras),
    client: "",
  };
}
