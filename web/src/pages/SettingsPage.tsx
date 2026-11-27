import { useCallback, useEffect, useState } from "react";
import { ApiError, apiGet, apiPost, apiPut, errorMessage } from "../api";
import type { PageProps } from "../App";
import { Notice } from "../components/Notice";
import { describeKinds, plural } from "../format";
import { EXCLUDED_LABELS } from "../labels";
import type { AppPaths, ConfigPayload, GoogleList, MappingSample, RunSummary, SyncConfig, ThingsStructure } from "../types";
import { AccountSection } from "./settings/AccountSection";
import { ListsSection } from "./settings/ListsSection";
import { MappingSection } from "./settings/MappingSection";
import { PathsSection } from "./settings/PathsSection";
import { PolicySection } from "./settings/PolicySection";
import { SafetySection, ScheduleSection } from "./settings/SafetySection";
import { ScopeSection } from "./settings/ScopeSection";

interface ImpactResult {
  summary: RunSummary;
  samples: MappingSample[];
  warnings: string[];
}

interface BindResult extends ConfigPayload {
  created: string[];
  missing: string[];
  lists: GoogleList[];
}

function sameConfig(left: SyncConfig, right: SyncConfig): boolean {
  return JSON.stringify(left) === JSON.stringify(right);
}

function ImpactSummary({ impact }: { impact: ImpactResult }): JSX.Element {
  const summary: RunSummary = impact.summary;
  const excluded: Record<string, number> = summary.excluded ?? {};
  return (
    <Notice tone={(summary.blocks ?? []).length > 0 ? "warn" : "info"} title="With these settings, the next sync would">
      <p>
        Mirror {summary.in_scope} of {summary.things_open} open to-dos: {describeKinds(summary)}.
      </p>
      {Object.keys(excluded).length > 0 ? (
        <ul className="plain-list">
          {Object.keys(excluded).map((key: string) => (
            <li key={key}>
              {excluded[key]} not mirrored · {EXCLUDED_LABELS[key] ?? key}
            </li>
          ))}
        </ul>
      ) : null}
      {(summary.blocks ?? []).map((block) => (
        <p key={block.code} className="warn-text">
          Safety check: {block.message}
        </p>
      ))}
      {(impact.samples ?? []).length > 0 ? <p className="small">Examples of your own to-dos are shown above, under “How a to-do appears on Google”.</p> : null}
      <p className="muted small">Nothing has been saved or changed.</p>
    </Notice>
  );
}

export function SettingsPage({ status, refresh }: PageProps): JSX.Element {
  const [payload, setPayload] = useState<ConfigPayload | null>(null);
  const [draft, setDraft] = useState<SyncConfig | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<string>("");
  const [saved_note, setSavedNote] = useState<string>("");
  const [busy, setBusy] = useState<string>("");
  const [impact, setImpact] = useState<ImpactResult | null>(null);
  const [google_lists, setGoogleLists] = useState<GoogleList[] | null>(null);
  const [lists_problem, setListsProblem] = useState<string>("");
  const [structure, setStructure] = useState<ThingsStructure | null>(null);
  const [structure_problem, setStructureProblem] = useState<string>("");
  const [paths, setPaths] = useState<AppPaths | null>(null);
  const [paths_problem, setPathsProblem] = useState<string>("");
  const signed_in: boolean = status.google.signed_in;

  const adopt = useCallback((next: ConfigPayload): void => {
    setPayload(next);
    setDraft(next.config);
    setErrors({});
    setProblem("");
    setImpact(null);
  }, []);

  const loadPaths = useCallback((): void => {
    apiGet<AppPaths>("/api/paths")
      .then((result: AppPaths) => {
        setPaths(result);
        setPathsProblem("");
      })
      .catch((caught: unknown) => setPathsProblem(errorMessage(caught)));
  }, []);

  useEffect((): void => {
    apiGet<ConfigPayload>("/api/config")
      .then(adopt)
      .catch((caught: unknown) => setProblem(errorMessage(caught)));
    loadPaths();
    apiGet<ThingsStructure>("/api/things/structure")
      .then(setStructure)
      .catch((caught: unknown) => setStructureProblem(errorMessage(caught)));
  }, [adopt, loadPaths]);

  useEffect((): void => {
    if (!signed_in) {
      setGoogleLists(null);
      setListsProblem("Sign in to Google to choose lists.");
      return;
    }
    setListsProblem("");
    apiGet<{ lists: GoogleList[] }>("/api/google/lists")
      .then((result) => setGoogleLists(result.lists))
      .catch((caught: unknown) => setListsProblem(errorMessage(caught)));
  }, [signed_in]);

  const update = useCallback((patch: Partial<SyncConfig>): void => {
    setDraft((current: SyncConfig | null) => (current ? { ...current, ...patch } : current));
    setSavedNote("");
    setImpact(null);
  }, []);

  const handleFailure = (caught: unknown): void => {
    if (caught instanceof ApiError && Object.keys(caught.fields).length > 0) {
      setErrors(caught.fields);
      setProblem("Some settings need attention. They are marked in the form above.");
    } else {
      setProblem(errorMessage(caught));
    }
  };

  const run = async (name: string, work: () => Promise<void>): Promise<void> => {
    setBusy(name);
    setProblem("");
    setErrors({});
    try {
      await work();
    } catch (caught: unknown) {
      handleFailure(caught);
    } finally {
      setBusy("");
    }
  };

  const save = (): Promise<void> =>
    run("save", async () => {
      adopt(await apiPut<ConfigPayload>("/api/config", { config: draft }));
      setSavedNote("Settings saved.");
      setImpact(null);
      loadPaths();
      await refresh();
    });

  const previewImpact = (): Promise<void> =>
    run("impact", async () => {
      setImpact(await apiPost<ImpactResult>("/api/config/preview", { config: draft }));
    });

  const bindByName = (create_missing: boolean): Promise<void> =>
    run("bind", async () => {
      const result: BindResult = await apiPost<BindResult>("/api/google/bind", { create_missing });
      setPayload(result);
      setGoogleLists(result.lists);
      update({ list_bindings: result.config.list_bindings });
      const created_note: string = result.created.length > 0 ? " Created on Google: " + result.created.join(", ") + "." : "";
      const missing_note: string = result.missing.length > 0 ? " No Google list named: " + result.missing.join(", ") + "." : "";
      setSavedNote("Lists matched by name and saved." + created_note + missing_note);
      await refresh();
    });

  if (!payload || !draft) {
    return (
      <div className="page">
        <h1>Settings</h1>
        {problem ? <Notice tone="error">{problem}</Notice> : <p className="muted">Loading</p>}
      </div>
    );
  }

  const dirty: boolean = !sameConfig(draft, payload.config);
  const error_count: number = Object.keys(errors).length;
  const section = { config: draft, options: payload.options, errors, update };

  return (
    <div className="page page-with-footer">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="muted">Changes take effect at the next sync, after you save.</p>
        </div>
      </header>
      <AccountSection status={status} refresh={refresh} />
      <ListsSection {...section} google_lists={google_lists} lists_problem={lists_problem} busy={busy !== ""} onBind={bindByName} />
      <ScopeSection {...section} structure={structure} structure_problem={structure_problem} />
      <MappingSection {...section} samples={impact ? impact.samples ?? [] : null} checking={busy === "impact"} can_check={busy === "" && signed_in} onShowExamples={previewImpact} />
      <PolicySection
        {...section}
        translator_configured={payload.translator_configured}
        onTranslatorChange={(configured: boolean) => setPayload({ ...payload, translator_configured: configured })}
      />
      <SafetySection {...section} />
      <ScheduleSection {...section} status={status} />
      <PathsSection {...section} paths={paths} paths_problem={paths_problem} />

      <div className="save-bar" role="region" aria-label="Save settings">
        <div className="save-bar-messages">
          {problem ? <Notice tone="error">{problem}</Notice> : null}
          {payload.warnings.map((warning: string) => (
            <Notice key={warning} tone="warn">
              {warning}
            </Notice>
          ))}
          {impact ? <ImpactSummary impact={impact} /> : null}
          {saved_note && !dirty ? <Notice tone="ok">{saved_note}</Notice> : null}
        </div>
        <div className="save-bar-actions">
          <span className="muted">{dirty ? "Unsaved changes" + (error_count > 0 ? " · " + plural(error_count, "field") + " to fix" : "") : "No unsaved changes"}</span>
          <div className="button-row">
            <button className="button" disabled={!dirty || busy !== ""} onClick={() => adopt(payload)}>
              Discard changes
            </button>
            <button className="button" disabled={busy !== "" || !signed_in} onClick={previewImpact}>
              {busy === "impact" ? "Checking" : "Preview impact"}
            </button>
            <button className="button button-primary" disabled={!dirty || busy !== ""} onClick={save}>
              {busy === "save" ? "Saving" : "Save settings"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
