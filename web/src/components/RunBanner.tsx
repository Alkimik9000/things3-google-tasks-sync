import { useState } from "react";
import { apiPost } from "../api";
import { MODE_LABELS, TRIGGER_LABELS } from "../labels";
import type { AppStatus, Run } from "../types";

interface RunBannerProps {
  status: AppStatus;
  onChange: () => Promise<void>;
}

function progressText(run: Run): string {
  const total: number = run.progress?.total ?? 0;
  if (total === 0) {
    return run.progress?.message || "Reading Things and Google";
  }
  return (run.progress?.done ?? 0) + " of " + total;
}

// Shown on every page while a sync or preview is running, in this app or elsewhere.
export function RunBanner({ status, onChange }: RunBannerProps): JSX.Element | null {
  const [cancelling, setCancelling] = useState<boolean>(false);
  const run: Run | null = status.current_run;
  if (!run) {
    return null;
  }
  const total: number = run.progress?.total ?? 0;
  const percent: number = total > 0 ? Math.round(((run.progress?.done ?? 0) / total) * 100) : 0;
  const can_cancel: boolean = status.jobs.running_here;

  const cancel = async (): Promise<void> => {
    setCancelling(true);
    try {
      await apiPost("/api/runs/cancel");
    } finally {
      await onChange();
    }
  };

  return (
    <div className="run-banner" role="status" aria-live="polite">
      <div className="run-banner-text">
        <strong>{run.mode === "apply" ? "Syncing" : MODE_LABELS[run.mode] + " in progress"}</strong>
        <span>{progressText(run)}</span>
        {!can_cancel ? <span className="muted">Started from: {TRIGGER_LABELS[run.trigger] ?? run.trigger}</span> : null}
      </div>
      <div
        className={"progress" + (total === 0 ? " progress-indeterminate" : "")}
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={total > 0 ? percent : undefined}
        aria-label="Sync progress"
      >
        <div className="progress-fill" style={{ width: total > 0 ? percent + "%" : undefined }} />
      </div>
      {can_cancel ? (
        <button type="button" className="button" onClick={cancel} disabled={cancelling}>
          {cancelling ? "Stopping after this change" : "Cancel"}
        </button>
      ) : null}
    </div>
  );
}
