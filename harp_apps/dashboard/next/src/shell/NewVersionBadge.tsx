import { Badge } from "@msqd/lydia/Components/Badges";

/** The API gives no link: the same address as `RELEASE_NOTES_URL` in `harp_apps/update_check/service.py`. */
const RELEASE_NOTES_URL = "https://docs.harp-project.net/en/stable/changelogs/index.html";

/** Shown only when the API reports a newer release, which it never does with the update check disabled. */
export function NewVersionBadge({ update }: { update: Apps.Dashboard.SystemUpdate }) {
  // A newer patch of the running line is often the latest release too: named once.
  const versions = [...new Set([update.latest_patch, update.latest])].filter(Boolean);

  return versions.length === 0 ? null : (
    <Badge color="success" className="flex-wrap gap-x-1">
      <span>New version available: {versions.join(", ")}.</span>{" "}
      <a href={RELEASE_NOTES_URL} target="_blank" rel="noreferrer" className="underline">
        Release notes
      </a>
    </Badge>
  );
}
