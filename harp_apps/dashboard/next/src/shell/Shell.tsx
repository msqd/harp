import { DefaultLayout } from "@msqd/lydia/Components/Layouts";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import {
  generatePath,
  Outlet,
  useLocation,
  useMatches,
  useNavigationType,
  useParams,
  useSearchParams,
} from "react-router";
import { systemInfoQuery } from "../domain/system";
import { AppLink } from "./AppLink";
import { InstanceStatus } from "./InstanceStatus";
import { currentDashboardUrl } from "./links";

/** What a route says about itself to the shell. */
export interface PageHandle {
  title: string;
  /** The path of the same view in the current dashboard, with the parameters of the route. */
  currentDashboard?: string;
  /** What of the address that view reads too, under the same names. Without it, the link carries no query string. */
  currentDashboardQuery?: (params: URLSearchParams) => URLSearchParams;
  /** The page of an address nothing answers to: no entry of the menu is current there, whatever its path starts with. */
  unknownAddress?: boolean;
}

/** The entries with no page here yet lead to the current dashboard. */
function navigation(pathname: string) {
  return [
    { name: "Overview", href: currentDashboardUrl("/") },
    { name: "Transactions", href: "/transactions", current: /^\/transactions(\/|$)/.test(pathname) },
    { name: "System", href: currentDashboardUrl("/system") },
  ];
}

/**
 * A link of a page leaves with it, and the browser then puts the focus back at the top of the document: it goes to the
 * new content instead. A focus which is still there, on an entry of the menu for one, is left alone.
 */
function useFocusKept() {
  const content = useRef<HTMLDivElement>(null);
  const { pathname } = useLocation();
  const redirected = useNavigationType() === "REPLACE";
  const previous = useRef(pathname);

  useEffect(() => {
    if (previous.current !== pathname && !redirected && document.activeElement === document.body) {
      content.current?.focus();
    }
    previous.current = pathname;
  }, [pathname, redirected]);

  return content;
}

/** The layout every page is shown in: it stays mounted from one route to the next. */
export function Shell() {
  // The last route which says something about itself: a child route with no handle keeps its parent's.
  const handle = useMatches()
    .filter((match) => match.handle)
    .at(-1)?.handle;
  const { title, currentDashboard, currentDashboardQuery, unknownAddress } = (handle ?? {}) as Partial<PageHandle>;
  const { pathname } = useLocation();
  const params = useParams();
  const [search] = useSearchParams();
  const query = currentDashboardQuery?.(search).toString();
  const content = useFocusKept();
  const system = useQuery(systemInfoQuery);

  useEffect(() => {
    if (title) {
      document.title = `${title} · HARP Dashboard`;
    }
  }, [title]);

  return (
    <DefaultLayout
      title={title}
      navBarProps={{ brand: "HARP", navigation: navigation(unknownAddress ? "" : pathname), linkComponent: AppLink }}
      // lydia's NavBar shows no user name and takes nothing at its end: what tells about the instance goes here.
      toolbar={
        <InstanceStatus
          system={system.data}
          error={system.error}
          currentDashboardPath={
            currentDashboard && `${generatePath(currentDashboard, params)}${query ? `?${query}` : ""}`
          }
        />
      }
    >
      {/* In line with the title, which lydia insets in its band. */}
      <div ref={content} tabIndex={-1} className="px-4 pt-4 focus:outline-hidden">
        <Outlet />
      </div>
    </DefaultLayout>
  );
}
