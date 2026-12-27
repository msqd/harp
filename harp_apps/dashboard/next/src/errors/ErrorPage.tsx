import { ErrorFallback } from "@msqd/lydia/Components/ErrorFallback";
import { useRouteError } from "react-router";

interface ErrorPageProps {
  error: unknown;
  /** The error itself is for developers: what it says can be of any kind. */
  showDetails?: boolean;
  className?: string;
}

/** What is shown instead of what failed. Both ways out load the application again, whatever state it was left in. */
export function ErrorPage({ error, showDetails = import.meta.env.DEV, className }: ErrorPageProps) {
  return (
    <ErrorFallback
      error={error}
      resetErrorBoundary={() => window.location.reload()}
      homeHref={import.meta.env.BASE_URL}
      showDetails={showDetails}
      className={className}
    />
  );
}

/** The error page of a route: the router clears the error when the address changes. */
export function RouteErrorPage({ className }: Pick<ErrorPageProps, "className">) {
  return <ErrorPage error={useRouteError()} className={className} />;
}
