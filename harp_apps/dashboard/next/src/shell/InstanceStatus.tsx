import { DevelopmentOnlyWarning } from "./DevelopmentOnlyWarning";
import { linkClassName } from "./linkClassName";
import { currentDashboardUrl, documentationUrl } from "./links";
import { NewVersionBadge } from "./NewVersionBadge";

export interface InstanceStatusProps {
  /** `GET /api/system`, once answered. */
  system?: Apps.Dashboard.System;
  /** Why the last request failed: what an earlier one answered is still shown. */
  error?: Error | null;
  /** The path of the view in the current dashboard, when there is one. */
  currentDashboardPath?: string;
}

/** What the shell says about the instance on every page. */
export function InstanceStatus({ system, error, currentDashboardPath }: InstanceStatusProps) {
  return (
    // A name or a version with no place to break at is cut only when a line of its own is too short for it.
    // biome-ignore lint/a11y/useSemanticElements: nothing here is a form field, which a fieldset would announce.
    <div
      role="group"
      aria-label="This instance"
      className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2 wrap-anywhere"
    >
      {error ? (
        <span role="alert" className="text-danger-700">
          The instance&apos;s information could not be loaded: {error.message}
        </span>
      ) : null}
      {system ? (
        <>
          {/* Typed as always there, yet an older instance answering a tab left open sends no `update`: a missing or null
              field is read as nothing to say, as in the current dashboard. */}
          <DevelopmentOnlyWarning
            settings={system.development_only_settings ?? []}
            documentationUrl={documentationUrl(system.version)}
          />
          {system.update ? <NewVersionBadge update={system.update} /> : null}
        </>
      ) : null}
      {currentDashboardPath ? (
        <a href={currentDashboardUrl(currentDashboardPath)} className={linkClassName}>
          Open in the current dashboard
        </a>
      ) : null}
      <a href={documentationUrl(system?.version)} target="_blank" rel="noreferrer" className={linkClassName}>
        Help
      </a>
      {system ? (
        <span className="flex flex-wrap justify-end gap-x-2">
          <span>{system.user === null ? "Not signed in" : `Signed in as ${system.user}`}</span>
          <span title={system.revision}>
            <span className="sr-only">Version </span>v{system.version}
          </span>
        </span>
      ) : null}
    </div>
  );
}
