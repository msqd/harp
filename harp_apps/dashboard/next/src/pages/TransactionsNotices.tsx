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

export interface ListFailureProps {
  message: string;
  /** The same list from its first page, when it was another one. */
  firstPage?: string;
  /** The whole list, when it was narrowed. */
  wholeList?: string;
}

/** In place of a list the API did not answer, with the ways out of what it may have refused. */
export function ListFailure({ message, firstPage, wholeList }: ListFailureProps) {
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <p role="alert" className="text-danger-700 wrap-anywhere">
        {message}
      </p>
      {firstPage === undefined ? null : (
        <Link to={firstPage} className={linkClassName}>
          Back to the first page
        </Link>
      )}
      {wholeList === undefined ? null : (
        <Link to={wholeList} className={linkClassName}>
          Reset the search and the filters
        </Link>
      )}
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

/** What an address asks for and neither the API nor this page can read. */
export function IgnoredFilters({ written, onRemove }: { written: string[]; onRemove: () => void }) {
  return (
    <div
      role="note"
      className="rounded border border-warning-300 bg-warning-50 px-3 py-2 text-sm text-gray-900 wrap-anywhere"
    >
      Ignored, as nothing can be read of it: {written.join(", ")}.{" "}
      <button type="button" onClick={onRemove} className={`${linkClassName} cursor-pointer`}>
        Remove from the address
      </button>
    </div>
  );
}
