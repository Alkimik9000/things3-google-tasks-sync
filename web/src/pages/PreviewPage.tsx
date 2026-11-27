import { useEffect, useState } from "react";
import { apiGet, apiPost, errorMessage } from "../api";
import type { PageProps } from "../App";
import { ActionTable } from "../components/ActionTable";
import { Notice } from "../components/Notice";
import { describeKinds, formatAgo, plural } from "../format";
import { RUN_STATUS_LABELS } from "../labels";
import { listNamesFromBindings } from "../listNames";
import type { Run, SafetyBlock, SyncAction } from "../types";

interface RunDetail {
  run: Run;
  actions: SyncAction[];
}

function countWrites(actions: SyncAction[]): number {
  return actions.filter((action: SyncAction) => action.kind !== "review").length;
}

function ResultNotice({ run, onOpenHistory }: { run: Run; onOpenHistory: () => void }): JSX.Element {
  const succeeded: boolean = run.status === "ok";
  const plan_changed: boolean = run.summary.error_code === "plan_changed";
  return (
    <Notice
      tone={succeeded ? "ok" : plan_changed ? "warn" : "error"}
      title={succeeded ? "Sync finished" : plan_changed ? "Nothing was changed" : RUN_STATUS_LABELS[run.status]}
      action={
        <button className="button" onClick={onOpenHistory}>
          Open in History
        </button>
      }
    >
      {succeeded ? plural(run.summary.done ?? 0, "change") + " applied (" + describeKinds(run.summary) + ")." : run.error}
      {succeeded && run.summary.converged === false ? " Some changes are still pending; preview again to see them." : ""}
    </Notice>
  );
}

export function PreviewPage({ status, refresh, navigate }: PageProps): JSX.Element {
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [problem, setProblem] = useState<string>("");
  const [busy, setBusy] = useState<boolean>(false);
  const [confirmed, setConfirmed] = useState<string[]>([]);
  const [applied_from, setAppliedFrom] = useState<number>(0);

  const preview: Run | null = status.last_preview;
  const preview_id: number = preview?.id ?? 0;
  const running: boolean = Boolean(status.current_run);
  const newer_apply: Run | null = status.last_apply && status.last_apply.id > preview_id ? status.last_apply : null;
  const superseded: boolean = Boolean(status.last_run && status.last_run.id > preview_id);

  useEffect((): void => {
    setConfirmed([]);
    if (preview_id === 0) {
      setDetail(null);
      return;
    }
    apiGet<RunDetail>("/api/runs/" + preview_id)
      .then(setDetail)
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
  }, [preview_id]);

  const start = async (body: Record<string, unknown>): Promise<void> => {
    setBusy(true);
    setProblem("");
    try {
      await apiPost("/api/runs", body);
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    } finally {
      setBusy(false);
      await refresh();
    }
  };

  const refreshPreview = (): Promise<void> => start({ mode: "dry_run" });
  const apply = async (): Promise<void> => {
    setAppliedFrom(preview_id);
    await start({ mode: "apply", confirmed_blocks: confirmed, expected_fingerprint: preview?.plan_fingerprint ?? "" });
  };

  const toggleBlock = (code: string): void => {
    setConfirmed(confirmed.includes(code) ? confirmed.filter((item: string) => item !== code) : confirmed.concat([code]));
  };

  const preparing: boolean = status.current_run?.mode === "dry_run";
  const loaded: boolean = Boolean(detail && detail.run.id === preview_id) && !preparing;
  const actions: SyncAction[] = loaded && detail ? detail.actions : [];
  const writes: number = countWrites(actions);
  const new_reviews: number = actions.length - writes;
  const blocks: SafetyBlock[] = preview?.summary.blocks ?? [];
  const all_confirmed: boolean = blocks.every((block: SafetyBlock) => confirmed.includes(block.code));
  const can_apply: boolean = !running && !busy && !superseded && preview?.status === "ok" && actions.length > 0 && all_confirmed;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Preview</h1>
          <p className="muted">
            {preview && !preparing
              ? "Prepared " + formatAgo(preview.finished_at) + ". Nothing has been changed."
              : "A preview lists every change before anything is written."}
          </p>
        </div>
        <div className="button-row">
          <button className="button" onClick={refreshPreview} disabled={busy || running}>
            {preview ? "Refresh preview" : "Preview changes"}
          </button>
          <button className="button button-primary" onClick={apply} disabled={!can_apply}>
            {writes > 0 ? "Apply " + plural(writes, "change") : "Apply"}
          </button>
        </div>
      </header>

      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {status.jobs.start_error ? <Notice tone="error" title="The sync could not start">{status.jobs.start_error}</Notice> : null}
      {newer_apply && applied_from > 0 && !running ? <ResultNotice run={newer_apply} onOpenHistory={() => navigate("history")} /> : null}
      {superseded && !running ? (
        <Notice tone="info" action={<button className="button" onClick={refreshPreview} disabled={busy}>Refresh preview</button>}>
          This preview is older than the latest activity. Refresh it to see what would change now.
        </Notice>
      ) : null}
      {preview && preview.status !== "ok" ? (
        <Notice tone="error" title="The preview could not be prepared">
          {preview.error}
        </Notice>
      ) : null}

      {!superseded && blocks.length > 0 ? (
        <section className="card card-warn" aria-labelledby="blocks-title">
          <h2 id="blocks-title">Safety checks to confirm</h2>
          <p>This sync is larger than your limits allow. Confirm each line to apply it anyway.</p>
          {blocks.map((block: SafetyBlock) => (
            <label key={block.code} className="check-row">
              <input type="checkbox" checked={confirmed.includes(block.code)} onChange={() => toggleBlock(block.code)} />
              <span>{block.message}</span>
            </label>
          ))}
        </section>
      ) : null}

      {(preview?.summary.warnings ?? []).map((warning: string) => (
        <Notice key={warning} tone="warn">
          {warning}
        </Notice>
      ))}

      {preparing ? <p className="muted">Reading Things and Google to prepare a new preview.</p> : null}
      {preview && preview.status === "ok" && actions.length === 0 && loaded ? (
        <div className="empty-state">
          <h2>Everything is in sync</h2>
          <p>
            {preview.summary.in_scope} to-dos are mirrored. There is nothing to change.
            {(preview.summary.review_waiting ?? 0) > 0 ? " " + plural(preview.summary.review_waiting ?? 0, "item") + " still waiting in Review." : ""}
          </p>
        </div>
      ) : null}

      {actions.length > 0 ? (
        <>
          {new_reviews > 0 ? (
            <p className="muted">
              {plural(new_reviews, "change")} made on Google will be added to Review for your decision. They do not change Things.
            </p>
          ) : null}
          <ActionTable actions={actions} list_names={listNamesFromBindings(status.bindings)} show_status={false} />
        </>
      ) : null}
    </div>
  );
}
