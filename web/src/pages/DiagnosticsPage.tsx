import { useCallback, useEffect, useState } from "react";
import { apiGet, apiPost, errorMessage } from "../api";
import type { PageProps } from "../App";
import { Notice } from "../components/Notice";
import { formatBytes, formatTime, plural } from "../format";
import type { AppFolder, AppPaths, BackupInfo, CheckResult } from "../types";

const RESET_WORD: string = "RESET";
const STATUS_WORDS: Record<string, string> = { ok: "OK", warn: "Check", fail: "Problem" };

interface CheckReport {
  at: string;
  results: CheckResult[];
}

interface BackupListing {
  backups: BackupInfo[];
  excluded_links: number;
}

function CheckRow({ result }: { result: CheckResult }): JSX.Element {
  const links: string[] = result.data?.links ?? [];
  return (
    <li className={"check check-" + result.status}>
      <span className={"check-mark check-mark-" + result.status}>{STATUS_WORDS[result.status]}</span>
      <div>
        <strong>{result.title}</strong>
        <p dir="auto">{result.detail}</p>
        {result.fix ? <p className="check-fix">What to do: {result.fix}</p> : null}
        {links.length > 0 ? (
          <p className="small">
            {links.slice(0, 20).map((link: string, index: number) => (
              <a key={link} href={link} className="inline-link">
                Open in Things {links.length > 1 ? index + 1 : ""}
              </a>
            ))}
          </p>
        ) : null}
      </div>
    </li>
  );
}

function StateSection({ running, onDone }: { running: boolean; onDone: () => Promise<void> }): JSX.Element {
  const [listing, setListing] = useState<BackupListing | null>(null);
  const [problem, setProblem] = useState<string>("");
  const [note, setNote] = useState<string>("");
  const [restore_name, setRestoreName] = useState<string>("");
  const [reset_text, setResetText] = useState<string>("");
  const [busy, setBusy] = useState<boolean>(false);

  const load = useCallback(async (): Promise<void> => {
    try {
      setListing(await apiGet<BackupListing>("/api/state/backups"));
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    }
  }, []);

  useEffect((): void => {
    void load();
  }, [load]);

  const act = async (work: () => Promise<string>): Promise<void> => {
    setBusy(true);
    setProblem("");
    setNote("");
    try {
      setNote(await work());
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    } finally {
      setBusy(false);
      setRestoreName("");
      setResetText("");
      await load();
      await onDone();
    }
  };

  const makeBackup = (): Promise<void> =>
    act(async () => {
      const result: { name: string } = await apiPost("/api/state/backup");
      return "Backup saved as " + result.name + ".";
    });
  const restore = (name: string): Promise<void> =>
    act(async () => {
      await apiPost("/api/state/restore", { name });
      return "Sync state restored from " + name + ". Preview before the next sync.";
    });
  const reset = (): Promise<void> =>
    act(async () => {
      const result: { backup: string } = await apiPost("/api/state/reset", { confirm: reset_text });
      return "Sync state was reset. The previous state was kept as " + result.backup + ".";
    });
  const resume = (): Promise<void> =>
    act(async () => {
      const result: { resumed: number } = await apiPost("/api/state/resume-excluded");
      return plural(result.resumed, "to-do") + " will sync again from the next run.";
    });

  return (
    <section className="card" aria-labelledby="state-title">
      <h2 id="state-title">Sync state</h2>
      <p className="muted">
        The record of which Things to-do matches which Google task. It is backed up before every sync. Your tasks in Things and Google are not part of it.
      </p>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {note ? <Notice tone="ok">{note}</Notice> : null}
      <div className="button-row">
        <button className="button" disabled={busy || running} onClick={makeBackup}>
          Back up now
        </button>
        {listing && listing.excluded_links > 0 ? (
          <button className="button" disabled={busy || running} onClick={resume}>
            Resume syncing {plural(listing.excluded_links, "stopped to-do")}
          </button>
        ) : null}
      </div>
      <details>
        <summary>Backups ({listing?.backups.length ?? 0})</summary>
        <table className="table">
          <tbody>
            {(listing?.backups ?? []).map((backup: BackupInfo) => (
              <tr key={backup.name}>
                <td>{formatTime(new Date(backup.modified * 1000).toISOString())}</td>
                <td className="muted small">{backup.name}</td>
                <td className="number">{formatBytes(backup.size)}</td>
                <td className="number">
                  {restore_name === backup.name ? (
                    <span className="button-row">
                      <button className="button button-small button-danger" disabled={busy || running} onClick={() => restore(backup.name)}>
                        Replace current state
                      </button>
                      <button className="button button-small" onClick={() => setRestoreName("")}>
                        Keep current
                      </button>
                    </span>
                  ) : (
                    <button className="button button-small" disabled={busy || running} onClick={() => setRestoreName(backup.name)}>
                      Restore
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
      <details>
        <summary>Reset sync state</summary>
        <p>
          Forgets every match between Things and Google and all review decisions. The next sync re-matches tasks by their hidden Things id, with Things winning.
          Tasks are not deleted. A backup is kept.
        </p>
        <label className="inline-field">
          <span>Type {RESET_WORD} to confirm</span>
          <input className="input input-narrow" value={reset_text} onChange={(event) => setResetText(event.target.value)} autoComplete="off" />
          <button className="button button-danger" disabled={reset_text !== RESET_WORD || busy || running} onClick={reset}>
            Reset sync state
          </button>
        </label>
      </details>
    </section>
  );
}

function FilesSection(): JSX.Element {
  const [paths, setPaths] = useState<AppPaths | null>(null);
  const [problem, setProblem] = useState<string>("");

  useEffect((): void => {
    apiGet<AppPaths>("/api/paths")
      .then(setPaths)
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
  }, []);

  const openFolder = async (folder: string): Promise<void> => {
    setProblem("");
    try {
      await apiPost("/api/folders/open", { folder });
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    }
  };

  return (
    <section className="card" aria-labelledby="files-title">
      <h2 id="files-title">Files</h2>
      <p className="muted">Everything the sync stores is on this Mac, outside the project folder. The Google sign-in is in your Keychain, not in a file.</p>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      <table className="table">
        <tbody>
          {(paths?.folders ?? []).map((folder: AppFolder) => (
            <tr key={folder.id}>
              <td>{folder.label}</td>
              <td className="muted small" dir="ltr">
                {folder.path}
              </td>
              <td className="number">
                <button className="button button-small" onClick={() => openFolder(folder.id)}>
                  Show in Finder
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export function DiagnosticsPage({ status, refresh }: PageProps): JSX.Element {
  const [report, setReport] = useState<CheckReport | null>(null);
  const [problem, setProblem] = useState<string>("");
  const [checking, setChecking] = useState<boolean>(false);

  useEffect((): void => {
    apiGet<CheckReport>("/api/diagnostics")
      .then(setReport)
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
  }, []);

  const runChecks = async (): Promise<void> => {
    setChecking(true);
    setProblem("");
    try {
      setReport(await apiPost<CheckReport>("/api/diagnostics/run"));
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    } finally {
      setChecking(false);
    }
  };

  const results: CheckResult[] = report?.results ?? [];
  const failing: number = results.filter((result: CheckResult) => result.status === "fail").length;
  const warning: number = results.filter((result: CheckResult) => result.status === "warn").length;

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Diagnostics</h1>
          <p className="muted">
            {report?.at
              ? "Checked " + formatTime(report.at) + ": " + (failing + warning === 0 ? "all good" : plural(failing, "problem") + ", " + plural(warning, "thing") + " to check")
              : "Checks Things, Google, permissions and the schedule. Read-only."}
          </p>
        </div>
        <div className="button-row">
          <a className="button" href="/api/logs/export" download>
            Export for troubleshooting
          </a>
          <button className="button button-primary" onClick={runChecks} disabled={checking}>
            {checking ? "Checking" : "Run checks"}
          </button>
        </div>
      </header>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {results.length > 0 ? (
        <ul className="check-list">
          {results.map((result: CheckResult) => (
            <CheckRow key={result.id} result={result} />
          ))}
        </ul>
      ) : (
        <p className="muted">{checking ? "Running the checks" : "No checks have been run yet."}</p>
      )}
      <StateSection running={Boolean(status.current_run)} onDone={refresh} />
      <FilesSection />
    </div>
  );
}
