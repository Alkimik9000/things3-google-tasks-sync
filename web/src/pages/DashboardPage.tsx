import { useState } from "react";
import { apiPost, errorMessage } from "../api";
import type { PageProps } from "../App";
import { Notice } from "../components/Notice";
import { describeKinds, formatAgo, formatTime, plural } from "../format";
import { EXCLUDED_LABELS, RUN_STATUS_LABELS } from "../labels";
import { BUCKET_ORDER, bucketName } from "../listNames";
import type { AppStatus, Run } from "../types";

function headline(status: AppStatus): { text: string; tone: string } {
  const last: Run | null = status.last_apply;
  if (status.current_run) {
    return { text: status.current_run.mode === "apply" ? "Syncing" : "Preparing a preview", tone: "busy" };
  }
  if (status.next_step !== "ready") {
    return { text: "Setup is not finished", tone: "warn" };
  }
  if (last && (last.status === "failed" || last.status === "partial" || last.status === "blocked")) {
    return { text: "The last sync needs attention", tone: "error" };
  }
  if (status.open_reviews > 0) {
    return { text: plural(status.open_reviews, "item needs", "items need") + " your review", tone: "warn" };
  }
  return { text: "Google Tasks mirrors Things", tone: "ok" };
}

function scheduleText(status: AppStatus): string {
  if (!status.schedule.enabled) {
    return "Off";
  }
  return status.schedule.agent.loaded ? "Every " + status.schedule.interval_minutes + " min" : "On, but not loaded";
}

interface SetupProps {
  status: AppStatus;
  busy: boolean;
  onSignIn: () => void;
  onBind: () => void;
  onPreview: () => void;
  onOpenSettings: () => void;
  onOpenDiagnostics: () => void;
}

// The one thing to do next while setup is incomplete.
function SetupStep(props: SetupProps): JSX.Element | null {
  const { status, busy } = props;
  switch (status.next_step) {
    case "things_missing":
      return (
        <Notice tone="error" title="Things 3 was not found on this Mac" action={<button className="button" onClick={props.onOpenDiagnostics}>Open Diagnostics</button>}>
          Open Things 3 once so its database exists, then run the checks.
        </Notice>
      );
    case "client_file_missing":
      return (
        <Notice tone="error" title="The Google OAuth client file is missing" action={<button className="button" onClick={props.onOpenDiagnostics}>Open Diagnostics</button>}>
          Diagnostics shows where the file belongs.
        </Notice>
      );
    case "sign_in":
      return (
        <Notice
          tone="warn"
          title={status.jobs.signing_in ? "Finish signing in in your browser" : "Sign in to Google"}
          action={
            <button className="button button-primary" onClick={props.onSignIn} disabled={busy || status.jobs.signing_in}>
              {status.jobs.signing_in ? "Waiting for Google" : "Sign in to Google"}
            </button>
          }
        >
          {status.jobs.sign_in_error || "A Google page opens in your browser. The sign-in is stored in your macOS Keychain."}
        </Notice>
      );
    case "bind_lists":
      return (
        <Notice
          tone="warn"
          title="Choose the Google lists to mirror into"
          action={
            <>
              <button className="button button-primary" onClick={props.onBind} disabled={busy}>
                Match lists by name
              </button>
              <button className="button" onClick={props.onOpenSettings}>
                Choose in Settings
              </button>
            </>
          }
        >
          Matching uses Google lists named Inbox, Today, Upcoming, Anytime and Someday. Nothing is created or changed.
        </Notice>
      );
    case "first_sync":
      return (
        <Notice tone="info" title="Ready for the first sync" action={<button className="button button-primary" onClick={props.onPreview} disabled={busy}>Preview changes</button>}>
          A preview lists every change first. Nothing is written until you apply it.
        </Notice>
      );
    default:
      return null;
  }
}

function LastRunCard({ run }: { run: Run }): JSX.Element {
  const excluded: Record<string, number> = run.summary.excluded ?? {};
  const excluded_keys: string[] = Object.keys(excluded);
  return (
    <section className="card" aria-labelledby="last-run-title">
      <h2 id="last-run-title">Last sync</h2>
      <p>
        <span className={"status-text status-" + run.status}>{RUN_STATUS_LABELS[run.status]}</span>
        {" · "}
        {formatTime(run.finished_at || run.started_at)}
        {" · "}
        {describeKinds(run.summary)}
      </p>
      {run.error ? <p className="error-text">{run.error}</p> : null}
      {(run.summary.warnings ?? []).map((warning: string) => (
        <p key={warning} className="warn-text">
          {warning}
        </p>
      ))}
      {excluded_keys.length > 0 ? (
        <details>
          <summary>
            {run.summary.in_scope} of {run.summary.things_open} open to-dos are mirrored
          </summary>
          <ul className="plain-list">
            {excluded_keys.map((key: string) => (
              <li key={key}>
                {excluded[key]} · {EXCLUDED_LABELS[key] ?? key}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

export function DashboardPage({ status, refresh, navigate }: PageProps): JSX.Element {
  const [busy, setBusy] = useState<boolean>(false);
  const [problem, setProblem] = useState<string>("");
  const running: boolean = Boolean(status.current_run);
  const state: { text: string; tone: string } = headline(status);
  const by_bucket: Record<string, number> = status.last_apply?.summary.in_scope_by_bucket ?? {};

  const act = async (work: () => Promise<unknown>): Promise<void> => {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    } finally {
      setBusy(false);
      await refresh();
    }
  };

  const preview = (): Promise<void> =>
    act(async () => {
      await apiPost("/api/runs", { mode: "dry_run" });
      navigate("preview");
    });
  const syncNow = (): Promise<void> => act(() => apiPost("/api/runs", { mode: "apply" }));

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className={"headline headline-" + state.tone}>{state.text}</p>
        </div>
        {status.next_step === "ready" ? (
          <div className="button-row">
            {status.dry_run_default ? (
              <button className="button button-primary" onClick={preview} disabled={busy || running}>
                Preview changes
              </button>
            ) : (
              <>
                <button className="button" onClick={preview} disabled={busy || running}>
                  Preview changes
                </button>
                <button className="button button-primary" onClick={syncNow} disabled={busy || running}>
                  Sync now
                </button>
              </>
            )}
          </div>
        ) : null}
      </header>

      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {status.jobs.start_error ? <Notice tone="error" title="The sync could not start">{status.jobs.start_error}</Notice> : null}
      <SetupStep
        status={status}
        busy={busy || running}
        onSignIn={() => act(() => apiPost("/api/google/signin"))}
        onBind={() => act(() => apiPost("/api/google/bind", { create_missing: false }))}
        onPreview={preview}
        onOpenSettings={() => navigate("settings")}
        onOpenDiagnostics={() => navigate("diagnostics")}
      />
      {status.last_apply?.status === "blocked" && !running ? (
        <Notice tone="warn" title="A safety check stopped the last sync" action={<button className="button" onClick={preview}>Review in Preview</button>}>
          {status.last_apply.error}
        </Notice>
      ) : null}
      {status.open_reviews > 0 ? (
        <Notice tone="warn" action={<button className="button" onClick={() => navigate("review")}>Open Review</button>}>
          {plural(status.open_reviews, "Google task")} {status.open_reviews === 1 ? "is" : "are"} waiting for your decision. Things is not changed until you choose.
        </Notice>
      ) : null}
      {status.schedule.enabled && status.settings_need_manual_sync ? (
        <Notice tone="warn" title="Scheduled runs are only previewing">
          Settings changed since the last sync you ran yourself. Run a sync here once to let the schedule apply changes again.
        </Notice>
      ) : null}
      {status.dry_run_default && status.next_step === "ready" ? (
        <p className="muted small">Changes are applied from the preview. To sync in one click, turn off “Always preview first” in Settings.</p>
      ) : null}

      <div className="stat-grid">
        <div className="stat">
          <span className="stat-value">{status.links_active}</span>
          <span className="stat-label">to-dos mirrored</span>
        </div>
        <div className="stat">
          <span className="stat-value">{status.open_reviews}</span>
          <span className="stat-label">waiting for review</span>
        </div>
        <div className="stat">
          <span className="stat-value stat-value-text">{formatAgo(status.last_apply?.finished_at)}</span>
          <span className="stat-label">last sync</span>
        </div>
        <div className="stat">
          <span className="stat-value stat-value-text">{scheduleText(status)}</span>
          <span className="stat-label">schedule</span>
        </div>
      </div>

      <section className="card" aria-labelledby="lists-title">
        <h2 id="lists-title">Lists</h2>
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Things list</th>
              <th scope="col">Google Tasks</th>
              <th scope="col" className="number">
                To-dos at last sync
              </th>
            </tr>
          </thead>
          <tbody>
            {BUCKET_ORDER.map((bucket: string) => (
              <tr key={bucket}>
                <td>{bucketName(bucket)}</td>
                <td>{status.bindings[bucket] ? "Mirrored" : <span className="muted">Not synced</span>}</td>
                <td className="number">{status.bindings[bucket] ? by_bucket[bucket] ?? 0 : "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {status.last_apply ? <LastRunCard run={status.last_apply} /> : null}
    </div>
  );
}
