import { QueryClientProvider, QueryObserver } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, type RouteObject, RouterProvider } from "react-router";
import { createQueryClient } from "./api/createQueryClient";
import { systemInfoQuery } from "./domain/system";
import { ErrorBoundary } from "./errors/ErrorBoundary";
import { ErrorPage } from "./errors/ErrorPage";
import { createErrorReporter } from "./errors/reporter";

interface Application {
  routes: RouteObject[];
  /** Loads what sends errors to Sentry: called on an instance with a DSN only. */
  loadSentry: Parameters<typeof createErrorReporter>[0];
}

/** Draws the application, or the error page when it cannot start. */
export function mount(container: Element, { routes, loadSentry }: Application) {
  const reporter = createErrorReporter(loadSentry);
  const failed = (error: unknown) => {
    console.error(error);
    reporter.report(error);
  };
  // Every error an error page is shown for, the ones the router catches included, and no other one.
  const root = createRoot(container, { onCaughtError: failed, onUncaughtError: failed });

  try {
    const client = createQueryClient();
    // Asked here, as a shell which fails asks nothing; the shell shares the request.
    new QueryObserver(client, systemInfoQuery).subscribe(({ data }) => data && reporter.connect(data));
    // Without its last slash, for `/next` to be the home page as well as `/next/`.
    const basename = import.meta.env.BASE_URL.replace(/\/$/, "");
    const router = createBrowserRouter(routes, { basename });
    root.render(
      <StrictMode>
        <ErrorBoundary>
          <QueryClientProvider client={client}>
            <RouterProvider router={router} />
          </QueryClientProvider>
        </ErrorBoundary>
      </StrictMode>,
    );
  } catch (error) {
    failed(error);
    root.render(<ErrorPage error={error} className="min-h-screen" />);
  }
  return root;
}
