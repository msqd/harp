import { Button } from "@msqd/lydia/Components/Buttons";
import { Dialog } from "@msqd/lydia/Components/Dialog";
import { P } from "@msqd/lydia/Components/Typography";
import { useState } from "react";
import { linkClassName } from "./linkClassName";

interface DevelopmentOnlyWarningProps {
  settings: Apps.Dashboard.DevelopmentOnlySetting[];
  /** Where going to production is documented. */
  documentationUrl: string;
}

/** Shown when the instance runs with settings which are fine on a laptop and unsafe in production. */
export function DevelopmentOnlyWarning({ settings, documentationUrl }: DevelopmentOnlyWarningProps) {
  const [open, setOpen] = useState(false);

  return settings.length === 0 ? null : (
    <>
      <Button
        type="button"
        variant="secondary"
        size="xs"
        aria-haspopup="dialog"
        className="bg-warning-50 text-warning-700 ring-warning-600/30 hover:bg-warning-100"
        onClick={() => setOpen(true)}
      >
        {settings.length} development-only {settings.length === 1 ? "setting" : "settings"}
      </Button>
      <Dialog
        isOpen={open}
        onClose={() => setOpen(false)}
        title="Development-only settings in use"
        description="Fine on a laptop, not for production. What to change:"
        // lydia 0.13.0 sizes a Dialog in shares of the viewport only (214px of a phone's 390 by default), and does not
        // position its panel, which leaves the close button in the corner of the screen.
        contentClassName="relative max-w-lg text-left"
        titleClassName="pr-8"
      >
        <ul className="mt-3 divide-y divide-gray-200">
          {settings.map((setting) => (
            <li key={setting.name} className="py-2">
              <code className="font-mono font-medium text-gray-900 wrap-anywhere">{setting.name}</code>
              <P className="mt-1 text-sm text-gray-700 wrap-anywhere">{setting.message}</P>
            </li>
          ))}
        </ul>
        <a href={documentationUrl} target="_blank" rel="noreferrer" className={linkClassName}>
          Going to production (documentation)
        </a>
      </Dialog>
    </>
  );
}
