import { Card } from "@msqd/lydia/Components/Cards";
import { Link } from "react-router";
import { linkClassName } from "../shell/linkClassName";

export function InProgressBanner({ count }: { count: number }) {
  return (
    <Card contentClassName="px-4 py-3 sm:p-3 text-sm text-gray-700">
      {count === 1
        ? "1 transaction in progress, listed once it ends."
        : `${count} transactions in progress, listed once they end.`}
    </Card>
  );
}

/**
 * Over the rows of the previous page or search, while the new ones load: it stays in sight down the list, moves nothing,
 * lets clicks through, and shows only when the answer takes a while.
 */
export function KeptRows({ shown }: { shown: boolean }) {
  return (
    <div role="status" className="pointer-events-none sticky top-4 z-10 flex h-0 justify-center">
      {shown ? (
        <p className="h-fit rounded-full bg-gray-900 px-4 py-2 text-sm text-white shadow-lg transition-opacity delay-200 starting:opacity-0">
          Loading… These rows are the previous ones.
        </p>
      ) : null}
    </div>
  );
}

/** In place of a list the API did not answer. */
export function ListFailure({ message }: { message: string }) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p role="alert" className="text-danger-700">
        {message}
      </p>
      <Link to="/transactions" className={linkClassName}>
        Back to the first page
      </Link>
    </div>
  );
}

export function UpdateFailure({ message, since }: { message: string; since: number }) {
  return (
    <p role="alert" className="text-danger-700">
      The last update failed: {message} The list is the one of {new Date(since).toLocaleTimeString()}.
    </p>
  );
}

/** The filters of an address from the current dashboard, which this list does not apply. */
export function UnappliedFilters({ names, currentDashboard }: { names: string[]; currentDashboard: string }) {
  return (
    <div role="note" className="rounded border border-warning-300 bg-warning-50 px-3 py-2 text-sm text-gray-900">
      Filters are not applied here yet: {names.join(", ")}.{" "}
      <a href={currentDashboard} className={linkClassName}>
        See the filtered list in the current dashboard
      </a>
      .
    </div>
  );
}
