import { Navbar } from "ui/Components/Navbar"

import { UpdateAvailable } from "./UpdateAvailable"

const items = [
  { label: "Overview", to: "/", exact: true },
  { label: "Transactions", to: "/transactions" },
  { label: "System", to: "/system" },
]

interface Versions {
  latestPatch?: string | null
  latest?: string | null
}

/** The header as the Layout builds it: the pill at the right end of the bar below `md`, next to the version from `md` up. */
const Header = (versions: Versions) => (
  <Navbar
    items={items}
    currentPath="/"
    leftChildren={<div className="text-white">HARP</div>}
    compactChildren={<UpdateAvailable {...versions} />}
    rightChildren={
      <div className="flex items-center gap-3">
        <div className="text-right text-sm text-white">
          anonymous
          <br />
          <span className="text-xs">Help v.0.14.0</span>
        </div>
        <UpdateAvailable {...versions} className="hidden md:block" />
      </div>
    }
  />
)

/** A newer patch of the running minor line exists. */
export const NewerPatch = () => <Header latestPatch="0.14.1" />

/** A newer patch, opened: the version and its release notes. */
export const NewerPatchOpened = () => <Header latestPatch="0.14.1" />
NewerPatchOpened.meta = { openWith: "update available" }

/** A newer release (next minor or major) exists, the running line is up to date. */
export const NewerRelease = () => <Header latest="0.15.0" />

/** Both a patch and a newer release: each is listed with its release notes. */
export const PatchAndRelease = () => <Header latestPatch="0.14.1" latest="0.15.0" />

/** Both, opened. */
export const PatchAndReleaseOpened = () => <Header latestPatch="0.14.1" latest="0.15.0" />
PatchAndReleaseOpened.meta = { openWith: "update available" }

/** Up to date, check disabled or failed: nothing is rendered. */
export const NoUpdate = () => <Header />

/** Phone portrait, opened: the pill sits at the right end of the bar and the popover spans the screen. */
export const Phone = () => <Header latestPatch="0.14.1" latest="0.15.0" />
Phone.meta = { viewport: { width: 390, height: 844 }, openWith: "update available" }

/** Small device in landscape: the hamburger layout, so the pill never pushes the navigation. */
export const Landscape = () => <Header latestPatch="0.14.1" />
Landscape.meta = { viewport: { width: 667, height: 375 } }
