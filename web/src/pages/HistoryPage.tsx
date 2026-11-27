import { useEffect, useState } from "react";
import { apiGet, errorMessage } from "../api";
import type { PageProps } from "../App";
import { ActionTable } from "../components/ActionTable";
import { Notice } from "../components/Notice";
import { describeKinds, formatClock, formatDuration, formatTime, plural } from "../format";
import { MODE_LABELS, RUN_STATUS_LABELS, TRIGGER_LABELS } from "../labels";
import { listNamesFromBindings } from "../listNames";
import type { Run, SyncAction, SyncEvent } from "../types";

interface RunDetail {
  run: Run;
  actions: SyncAction[];
}

function describeRun(run: Run): string {
  if (run.mode === "review") {
    return plural(run.summary.done ?? 0, "decision") + " applied";
  }
  if (run.mode === "apply" && run.status !== "blocked") {
    return plural(run.summary.done ?? 0, "change") + " applied" + ((run.summary.failed ?? 0) > 0 ? ", " + run.summary.failed + " failed" : "");
  }
  return describeKinds(run.summary);
}

function RunDetailView({ run_id, list_names, onBack }: { run_id: number; list_names: Record<string, string>; onBack: () => void }): JSX.Element {
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<SyncEvent[]>([]);
  const [problem, setProblem] = useState<string>("");

  useEffect((): void => {
    setDetail(null);
    Promise.all([
      apiGet<RunDetail>("/api/runs/" + run_id),
      apiGet<{ events: SyncEvent[] }>("/api/events?run_id=" + run_id + "&limit=2000"),
    ])
      .then(([run_detail, log]) => {
        setDetail(run_detail);
        setEvents(log.events.filter((event: SyncEvent) => event.level !== "progress"));
      })
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
  }, [run_id]);

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <button className="link-button" onClick={onBack}>
            ← All runs
          </button>
          <h1>Run {run_id}</h1>
          {detail ? (
            <p className="muted">
              {MODE_LABELS[detail.run.mode]} · {TRIGGER_LABELS[detail.run.trigger] ?? detail.run.trigger} · {formatTime(detail.run.started_at)} ·{" "}
              {formatDuration(detail.run.started_at, detail.run.finished_at)} ·{" "}
              <span className={"status-text status-" + detail.run.status}>{RUN_STATUS_LABELS[detail.run.status]}</span>
            </p>
          ) : null}
        </div>
      </header>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {detail?.run.error ? <Notice tone={detail.run.status === "blocked" ? "warn" : "error"}>{detail.run.error}</Notice> : null}
      {detail && detail.actions.length > 0 ? (
        <section aria-labelledby="run-changes-title">
          <h2 id="run-changes-title">{detail.run.mode === "dry_run" ? "Planned changes" : "Changes"}</h2>
          <ActionTable actions={detail.actions} list_names={list_names} show_status={detail.run.mode !== "dry_run"} />
        </section>
      ) : null}
      {detail && detail.actions.length === 0 ? <p className="muted">This run had nothing to change.</p> : null}
      <section aria-labelledby="run-log-title">
        <h2 id="run-log-title">Log</h2>
        <ol className="log">
          {events.map((event: SyncEvent) => (
            <li key={event.id} className={"log-line log-" + event.level}>
              <time>{formatClock(event.at)}</time>
              <span dir="auto">{event.message}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

export function HistoryPage({ status }: PageProps): JSX.Element {
  const [runs, setRuns] = useState<Run[]>([]);
  const [open_run, setOpenRun] = useState<number>(0);
  const [problem, setProblem] = useState<string>("");
  const [limit, setLimit] = useState<number>(50);
  const last_run_id: number = status.last_run?.id ?? 0;

  useEffect((): void => {
    apiGet<{ runs: Run[] }>("/api/runs?limit=" + limit)
      .then((result) => setRuns(result.runs))
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
  }, [last_run_id, limit]);

  if (open_run > 0) {
    return <RunDetailView run_id={open_run} list_names={listNamesFromBindings(status.bindings)} onBack={() => setOpenRun(0)} />;
  }

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>History</h1>
          <p className="muted">Every preview, sync and review decision, with what it changed.</p>
        </div>
      </header>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Started</th>
              <th scope="col">Type</th>
              <th scope="col">Started from</th>
              <th scope="col">Result</th>
              <th scope="col">What happened</th>
              <th scope="col" className="number">
                Took
              </th>
            </tr>
          </thead>
          <tbody>
            {runs.map((run: Run) => (
              <tr key={run.id}>
                <td>
                  <button className="link-button" onClick={() => setOpenRun(run.id)}>
                    {formatTime(run.started_at)}
                  </button>
                </td>
                <td>{MODE_LABELS[run.mode] ?? run.mode}</td>
                <td>{TRIGGER_LABELS[run.trigger] ?? run.trigger}</td>
                <td>
                  <span className={"status-text status-" + run.status}>{RUN_STATUS_LABELS[run.status] ?? run.status}</span>
                </td>
                <td>{run.error ? run.error : describeRun(run)}</td>
                <td className="number">{formatDuration(run.started_at, run.finished_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {runs.length === 0 ? <p className="empty">No runs yet.</p> : null}
      </div>
      {runs.length >= limit ? (
        <button className="button" onClick={() => setLimit(limit + 50)}>
          Show older runs
        </button>
      ) : null}
    </div>
  );
}
