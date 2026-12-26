import { Navigate, type RouteObject } from "react-router";
import { forCurrentDashboard } from "./domain/listUrl";
import { NotFoundPage } from "./pages/NotFoundPage";
import { TransactionsPage } from "./pages/TransactionsPage";
import { type PageHandle, Shell } from "./shell/Shell";

const home = <Navigate to="/transactions" replace />;

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <Shell />,
    children: [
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
    ],
  },
];
