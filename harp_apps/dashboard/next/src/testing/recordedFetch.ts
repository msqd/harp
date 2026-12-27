import badRequest from "./fixtures/transactions/list/invalid-parameter";
import page2 from "./fixtures/transactions/list/page-2";
import emptySearch from "./fixtures/transactions/list/search-empty";
import list from "./fixtures/transactions/list/success";

const recorded = [list, page2, emptySearch, badRequest];

/**
 * For the stories, which have neither an API nor msw: `fetch` answers what the API did when the fixtures were
 * recorded. Answers the function which puts the real one back, as a story's `beforeEach` does.
 */
export function recordedFetch() {
  const { fetch } = globalThis;
  globalThis.fetch = async (url) => {
    const answer = recorded.find(({ request }) => request.url === url);
    if (!answer) {
      throw new TypeError(`Not recorded: ${url}`);
    }
    return new Response(JSON.stringify(answer.body), { status: answer.status });
  };
  return () => {
    globalThis.fetch = fetch;
  };
}
