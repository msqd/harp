/**
 * The address of a view of the current dashboard. Absolute, which tells it from a route of this one for `AppLink`: the
 * two share their paths.
 */
export const currentDashboardUrl = (path: string) => new URL(path, window.location.origin).href;

/**
 * The user documentation of a version. Only a final release `X.Y.Z` is sure to have its `X.Y` line: anything else opens
 * the latest one, always better than a dead link.
 */
export function documentationUrl(version?: string) {
  const [, line] = version?.match(/^(\d+\.\d+)\.\d+$/) ?? [];
  return `https://docs.harp-project.net/en/${line ?? "latest"}/user/?utm_source=dashboard&utm_medium=help`;
}
