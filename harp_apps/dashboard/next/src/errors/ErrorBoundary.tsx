import { Component, type ReactNode } from "react";
import { ErrorPage } from "./ErrorPage";

/** The last resort, around the router: what fails in a route is caught by the route. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failure?: { error: unknown } }> {
  state: { failure?: { error: unknown } } = {};

  static getDerivedStateFromError(error: unknown) {
    return { failure: { error } };
  }

  render() {
    const { failure } = this.state;
    return failure ? <ErrorPage error={failure.error} className="min-h-screen" /> : this.props.children;
  }
}
