import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react"
import { ArrowUpCircleIcon } from "@heroicons/react/20/solid"

import { classNames } from "../../Utilities"

interface UpdateAvailableProps {
  /** Newer release of the running minor line, if any. */
  latestPatch?: string | null
  /** Newer release overall, if any. */
  latest?: string | null
  className?: string
}

const TITLE = "Update available"

const releaseNotesUrl = (version: string) => `https://docs.harp-project.net/en/stable/changelogs/${version}.html`

/**
 * Pill for the header: shown only when a newer HARP release exists. The pill is an icon (and the version from `md` up)
 * so it fits a phone in landscape; the popover names each newer version and links its release notes.
 */
function UpdateAvailable({ latestPatch, latest, className }: UpdateAvailableProps) {
  const versions = [...new Set([latestPatch, latest].filter((version): version is string => !!version))]
  if (versions.length === 0) {
    return null
  }
  return (
    <Popover className={classNames("relative", className)}>
      <PopoverButton
        aria-label={`${TITLE}: ${versions.join(", ")}`}
        className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-emerald-100 px-2 py-1 text-xs font-semibold text-emerald-950 ring-1 ring-emerald-300 hover:bg-emerald-200 focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
      >
        <ArrowUpCircleIcon className="h-4 w-4" aria-hidden="true" />
        <span aria-hidden="true" className="hidden md:inline">
          {versions[0]}
        </span>
      </PopoverButton>
      <PopoverPanel className="fixed inset-x-4 top-14 z-50 max-h-[calc(100vh-4.5rem)] overflow-y-auto rounded-lg bg-white p-4 text-left text-sm text-gray-900 shadow-lg ring-1 ring-black/10 sm:absolute sm:inset-x-auto sm:right-0 sm:top-auto sm:mt-2 sm:w-80">
        <p className="mb-2 font-semibold">{TITLE}</p>
        <ul className="space-y-1">
          {versions.map((version) => (
            <li key={version}>
              <a
                className="font-medium text-primary-800 underline"
                href={releaseNotesUrl(version)}
                target="_blank"
                rel="noreferrer"
              >
                {`HARP ${version}: release notes`}
              </a>
            </li>
          ))}
        </ul>
      </PopoverPanel>
    </Popover>
  )
}

export { UpdateAvailable }
