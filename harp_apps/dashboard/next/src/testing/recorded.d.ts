/** The shapes of the answers recorded in `fixtures/`, global as the API types they are checked against. */

interface RecordedRequest {
  method: string;
  /** Path and query. */
  url: string;
  body?: unknown;
}

interface RecordedAnswer {
  request: RecordedRequest;
  status: number;
  contentType: string;
}

interface Recorded<Body> extends RecordedAnswer {
  body: Body;
}

/** A stored body, as recorded: text, or base64 when it is binary. */
type RecordedBlob = RecordedAnswer & ({ text: string } | { base64: string });
