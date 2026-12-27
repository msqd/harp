import { Button } from "@msqd/lydia/Components/Buttons";

export interface LiveControlsProps {
  paused: boolean;
  onPausedChange: (paused: boolean) => void;
  onRefresh: () => void;
}

/** What acts on the live updates of the list. */
export function LiveControls({ paused, onPausedChange, onRefresh }: LiveControlsProps) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span role="status" className="text-sm text-gray-700">
        {paused ? "Live updates paused" : ""}
      </span>
      <Button variant="secondary" aria-label="Refresh transactions" onClick={onRefresh}>
        Refresh
      </Button>
      <Button
        variant="secondary"
        aria-label={paused ? "Resume live updates" : "Pause live updates"}
        onClick={() => onPausedChange(!paused)}
      >
        {paused ? "Resume" : "Pause"}
      </Button>
    </div>
  );
}
