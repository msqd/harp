import { useQuery } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import * as queries from "./api/createQueryClient";
import { jsonQueryFn } from "./api/fetchJson";
import * as errorPage from "./errors/ErrorPage";
import type { Send } from "./errors/reporter";
import { mount } from "./mount";
import { inShell } from "./routes";
import { answer } from "./testing/handlers";
import { server } from "./testing/server";

const failure = new Error("broken");
function Page(): never {
  throw failure;
}

const table = inShell([{ path: "page", element: <Page />, handle: { title: "Broken page" } }]);

const sent: unknown[] = [];
const createSender = vi.fn(
  (_dsn: string, _version: string): Send =>
    (error) =>
      void sent.push(error),
);
const loadSentry = vi.fn(async () => ({ createSender }));

let unmount = () => {};

async function start(routes = table) {
  const container = document.body.appendChild(document.createElement("div"));
  await act(async () => {
    const root = mount(container, { routes, loadSentry });
    unmount = () => {
      root.unmount();
      container.remove();
    };
  });
}

beforeEach(() => {
  window.history.replaceState(null, "", `${import.meta.env.BASE_URL}page`);
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  act(() => unmount());
  window.history.replaceState(null, "", "/");
  sent.length = 0;
  vi.restoreAllMocks();
  loadSentry.mockClear();
  createSender.mockClear();
});

test("sends the error of a page to the Sentry of the instance, thrown before it is known", async () => {
  server.use(answer("system/info", "sentry"));

  await start();

  await vi.waitFor(() => expect(sent).toEqual([failure]));
  expect(createSender.mock.calls).toEqual([["https://publickey@sentry.example.com/1", "1.2.3"]]);
  expect(screen.getByRole("alert")).toBeDefined();
});

test("on an instance without a DSN, loads and sends nothing", async () => {
  await start();

  await screen.findByText("Signed in as jane");
  expect(loadSentry).not.toHaveBeenCalled();
});

function Listing() {
  const { error } = useQuery({ queryKey: ["listing"], queryFn: jsonQueryFn("/api/transactions") });
  return error ? <p>Could not be listed.</p> : null;
}

test("a request the API fails, shown by the page, is not sent", async () => {
  server.use(answer("system/info", "sentry"), answer("transactions/list", "invalid-parameter"));

  await start(inShell([{ path: "page", element: <Listing /> }]));

  await screen.findByText("Could not be listed.");
  await vi.waitFor(() => expect(createSender).toHaveBeenCalled());
  expect(sent).toEqual([]);
});

test("a failure of the shell is sent, though the shell never asked about the instance", async () => {
  server.use(answer("system/info", "sentry"));

  await start([{ path: "page", element: <Page />, errorElement: <p role="alert">The error page</p> }]);

  await vi.waitFor(() => expect(sent).toEqual([failure]));
});

test("a failure outside the routes shows the error page", async () => {
  server.use(answer("system/info", "sentry"));

  await start([{ path: "page", element: <Page />, errorElement: <Page /> }]);

  expect(screen.getByRole("alert").textContent).toContain("Something went wrong");
  await vi.waitFor(() => expect(sent).toEqual([failure]));
});

test("a failure no error page is shown for is not sent", async () => {
  server.use(answer("system/info", "sentry"));
  const ofTheErrorPage = new Error("the error page");
  vi.spyOn(errorPage, "ErrorPage").mockImplementation(() => {
    throw ofTheErrorPage;
  });
  // Outside `act`, which throws what nothing catches before React is done with it.
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", false);
  const uncaught: unknown[] = [];
  const hold = (event: ErrorEvent) => {
    event.preventDefault();
    uncaught.push(event.error);
  };
  window.addEventListener("error", hold);
  const container = document.body.appendChild(document.createElement("div"));
  const root = mount(container, {
    routes: [{ path: "page", element: <Page />, errorElement: <Page /> }],
    loadSentry,
  });
  unmount = () => {
    root.unmount();
    container.remove();
  };

  await vi.waitFor(() => expect(createSender).toHaveBeenCalled());
  await new Promise((resolve) => setTimeout(resolve, 50));
  window.removeEventListener("error", hold);
  vi.unstubAllGlobals();

  expect(screen.queryByRole("alert")).toBeNull();
  expect(sent).not.toContain(ofTheErrorPage);
});

test("a failure before anything is drawn shows the error page", async () => {
  vi.spyOn(queries, "createQueryClient").mockImplementation(() => {
    throw failure;
  });

  await start();

  expect(screen.getByRole("alert").textContent).toContain("Something went wrong");
});

test("what is caught is still said in the console", async () => {
  await start();

  expect(vi.mocked(console.error).mock.calls).toContainEqual([failure]);
});
