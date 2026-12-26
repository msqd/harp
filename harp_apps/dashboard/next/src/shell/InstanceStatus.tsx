import { DevelopmentOnlyWarning } from "./DevelopmentOnlyWarning";
import { linkClassName } from "./linkClassName";
import { currentDashboardUrl, documentationUrl } from "./links";
import { NewVersionBadge } from "./NewVersionBadge";

export interface InstanceStatusProps {
  /** `GET /api/system`, once answered. */
  system?: Apps.Dashboard.System;
  /** Why it could not be asked. */
  error?: Error | null;
  /** The path of the view in the current dashboard, when there is one. */
  currentDashboardPath?: string;
}

/** What the shell says about the instance on every page. */
export function InstanceStatus({ system, error, currentDashboardPath }: InstanceStatusProps) {
  return (
    // biome-ignore lint/a11y/useSemanticElements: nothing here is a form field, which a fieldset would announce.
    <div role="group" aria-label="This instance" className="flex flex-wrap items-center justify-end gap-x-4 gap-y-2">
      {error && !system ? (
        <span role="alert" className="text-danger-700">
          {error.message}
        </span>
      ) : null}
      {system ? (
        <>
          <DevelopmentOnlyWarning
            settings={system.development_only_settings}
            documentationUrl={documentationUrl(system.version)}
          />
          <NewVersionBadge update={system.update} />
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
        <span className="flex gap-2">
          <span>{system.user === null ? "Not signed in" : `Signed in as ${system.user}`}</span>
          <span title={system.revision}>
            <span className="sr-only">Version </span>v{system.version}
          </span>
        </span>
      ) : null}
    </div>
  );
}
