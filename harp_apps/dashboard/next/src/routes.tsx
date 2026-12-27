import { Navigate, type RouteObject } from "react-router";
import { forCurrentDashboard } from "./domain/listUrl";
import { RouteErrorPage } from "./errors/ErrorPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { TransactionsPage } from "./pages/TransactionsPage";
import { type PageHandle, Shell } from "./shell/Shell";

const home = <Navigate to="/transactions" replace />;

/** Pages in the shell. One which fails leaves the shell around the error page; a shell which fails leaves nothing. */
export const inShell = (pages: RouteObject[]): RouteObject[] => [
  {
    path: "/",
    element: <Shell />,
    errorElement: <RouteErrorPage className="min-h-screen" />,
    children: [{ errorElement: <RouteErrorPage className="bg-transparent" />, children: pages }],
  },
];

export const routes = inShell([
  { index: true, element: home },
  // The server answers this address with the application too.
  { path: "index.html", element: home },
  {
    path: "transactions",
    element: <TransactionsPage />,
    handle: {
      title: "Transactions",
      currentDashboard: "/transactions",
      currentDashboardQuery: forCurrentDashboard,
    } satisfies PageHandle,
  },
  {
    path: "*",
    element: <NotFoundPage />,
    handle: { title: "Page not found", unknownAddress: true } satisfies PageHandle,
  },
]);
