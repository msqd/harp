import { QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { createMemoryRouter, type RouteObject, RouterProvider } from "react-router";
import { createQueryClient } from "../api/createQueryClient";
import { routes } from "../routes";

/** The application at an address, as `main.tsx` mounts it but with the history in memory. */
export function renderApp(path = "/", table: RouteObject[] = routes) {
  const router = createMemoryRouter(table, { initialEntries: [path] });
  const client = createQueryClient();
  // A failure is shown at once: retries are `createQueryClient`'s own business.
  client.setDefaultOptions({ queries: { retry: false } });
  const view = render(
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
  return { ...view, router, client };
}
