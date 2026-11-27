import { useCallback, useEffect, useMemo, useState } from "react";
import { apiGet, apiPost, errorMessage } from "../api";
import type { PageProps } from "../App";
import { Notice } from "../components/Notice";
import { formatTime, plural } from "../format";
import { FIELD_LABELS, REVIEW_KIND_HELP, REVIEW_KIND_LABELS } from "../labels";
import { listNamesFromBindings } from "../listNames";
import type { ResolveResult, ReviewItem, ReviewListing } from "../types";

const KIND_ORDER: string[] = [
  "conflict",
  "in_delete",
  "in_edit_title",
  "in_edit_notes",
  "in_edit_date",
  "in_complete",
  "in_reopen",
  "in_capture",
  "duplicate",
  "leftover",
];
const DESTRUCTIVE_CHOICES: string[] = ["delete_google"];
const VISIBLE_PER_GROUP: number = 50;

interface GroupProps {
  kind: string;
  items: ReviewItem[];
  listing: ReviewListing;
  list_names: Record<string, string>;
  disabled: boolean;
  failures: Record<number, string>;
  onResolve: (ids: number[], choice: string, date_target: string) => Promise<void>;
}

function valueText(value: string | null | undefined): string {
  return value === null || value === undefined || value === "" ? "(empty)" : value;
}

function ItemBody({ item, list_names }: { item: ReviewItem; list_names: Record<string, string> }): JSX.Element {
  const field: string | undefined = item.detail.field;
  if (field) {
    return (
      <div className="compare">
        <div>
          <span className="compare-label">{FIELD_LABELS[field]} in Things</span>
          <pre dir="auto">{valueText(item.detail.things_value)}</pre>
        </div>
        <div>
          <span className="compare-label">{FIELD_LABELS[field]} on Google</span>
          <pre dir="auto">{valueText(item.detail.google_value)}</pre>
        </div>
      </div>
    );
  }
  return (
    <div className="muted small">
      {list_names[item.google_list_id] ? "Google list: " + list_names[item.google_list_id] : ""}
      {item.detail.due ? " · Date: " + item.detail.due.slice(0, 10) : ""}
      {item.detail.notes ? <pre dir="auto">{item.detail.notes}</pre> : null}
    </div>
  );
}

function ReviewGroup({ kind, items, listing, list_names, disabled, failures, onResolve }: GroupProps): JSX.Element {
  const [selected, setSelected] = useState<number[]>([]);
  const [date_target, setDateTarget] = useState<string>("");
  const [pending_choice, setPendingChoice] = useState<string>("");
  const [limit, setLimit] = useState<number>(VISIBLE_PER_GROUP);
  const choices: string[] = listing.choices[kind] ?? [];
  const item_ids: number[] = items.map((item: ReviewItem) => item.id);
  const chosen: number[] = selected.filter((id: number) => item_ids.includes(id));
  const targets: number[] = chosen.length > 0 ? chosen : item_ids;
  const group_id: string = "review-group-" + kind;

  const toggle = (id: number): void => {
    setSelected(chosen.includes(id) ? chosen.filter((other: number) => other !== id) : chosen.concat([id]));
  };

  const pendingKey = (ids: number[], choice: string): string => choice + ":" + ids.join(",");
  const needsConfirmation = (ids: number[], choice: string): boolean => ids.length > 1 || DESTRUCTIVE_CHOICES.includes(choice);

  const choose = async (ids: number[], choice: string): Promise<void> => {
    if (needsConfirmation(ids, choice) && pending_choice !== pendingKey(ids, choice)) {
      setPendingChoice(pendingKey(ids, choice));
      return;
    }
    setPendingChoice("");
    await onResolve(ids, choice, date_target);
    setSelected([]);
  };

  const buttonText = (ids: number[], choice: string, suffix: string): string => {
    if (pending_choice !== pendingKey(ids, choice)) {
      return listing.choice_labels[choice] + suffix;
    }
    return "Confirm for " + plural(ids.length, "task") + ": " + listing.choice_labels[choice].toLowerCase();
  };

  return (
    <section className="card" aria-labelledby={group_id}>
      <div className="card-head">
        <div>
          <h2 id={group_id}>
            {REVIEW_KIND_LABELS[kind] ?? kind} <span className="count">{items.length}</span>
          </h2>
          <p className="muted">{REVIEW_KIND_HELP[kind]}</p>
        </div>
      </div>
      {items.length > 1 ? (
        <div className="bulk-bar">
          <label className="check-row">
            <input
              type="checkbox"
              checked={chosen.length === items.length}
              onChange={() => setSelected(chosen.length === items.length ? [] : item_ids)}
            />
            <span>{chosen.length > 0 ? chosen.length + " selected" : "Select all"}</span>
          </label>
          <div className="button-row">
            {choices.map((choice: string) => (
              <button
                key={choice}
                className={"button button-small" + (DESTRUCTIVE_CHOICES.includes(choice) ? " button-danger" : "")}
                disabled={disabled}
                onClick={() => choose(targets, choice)}
              >
                {buttonText(targets, choice, chosen.length > 0 ? " (" + chosen.length + ")" : " (all " + items.length + ")")}
              </button>
            ))}
            {pending_choice !== "" ? (
              <button className="link-button" onClick={() => setPendingChoice("")}>
                Cancel
              </button>
            ) : null}
          </div>
        </div>
      ) : null}
      {kind === "in_edit_date" || kind === "conflict" ? (
        <label className="inline-field">
          <span>When using a Google date in Things, set it as</span>
          <select className="input" value={date_target} onChange={(event) => setDateTarget(event.target.value)}>
            <option value="">the same kind of date it came from</option>
            <option value="deadline">the deadline</option>
            <option value="when">the When date</option>
          </select>
        </label>
      ) : null}
      <ul className="review-list">
        {items.slice(0, limit).map((item: ReviewItem) => (
          <li key={item.id} className="review-item">
            <div className="review-item-head">
              {items.length > 1 ? (
                <input type="checkbox" aria-label={"Select " + item.title} checked={chosen.includes(item.id)} onChange={() => toggle(item.id)} />
              ) : null}
              <strong dir="auto">{item.title || "(untitled)"}</strong>
              <span className="muted small">{formatTime(item.created_at)}</span>
            </div>
            <ItemBody item={item} list_names={list_names} />
            {item.detail.shortened ? (
              <p className="warn-text small">This note was shortened to fit Google, so the Google version cannot replace the note in Things.</p>
            ) : null}
            {failures[item.id] ? <p className="error-text">{failures[item.id]}</p> : null}
            <div className="button-row">
              {choices.map((choice: string) => (
                <button
                  key={choice}
                  className={"button button-small" + (DESTRUCTIVE_CHOICES.includes(choice) ? " button-danger" : "")}
                  disabled={disabled}
                  onClick={() => choose([item.id], choice)}
                >
                  {buttonText([item.id], choice, "")}
                </button>
              ))}
            </div>
          </li>
        ))}
      </ul>
      {items.length > limit ? (
        <button className="button" onClick={() => setLimit(limit + VISIBLE_PER_GROUP)}>
          Show {Math.min(VISIBLE_PER_GROUP, items.length - limit)} more of {items.length}
        </button>
      ) : null}
    </section>
  );
}

export function ReviewPage({ status, refresh, navigate }: PageProps): JSX.Element {
  const [listing, setListing] = useState<ReviewListing | null>(null);
  const [problem, setProblem] = useState<string>("");
  const [message, setMessage] = useState<string>("");
  const [working, setWorking] = useState<boolean>(false);
  const [failures, setFailures] = useState<Record<number, string>>({});
  const [sync_suggested, setSyncSuggested] = useState<boolean>(false);
  const open_reviews: number = status.open_reviews;

  const load = useCallback(async (): Promise<void> => {
    try {
      setListing(await apiGet<ReviewListing>("/api/review?status=open"));
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    }
  }, []);

  useEffect((): void => {
    void load();
  }, [load, open_reviews]);

  const groups: Record<string, ReviewItem[]> = useMemo((): Record<string, ReviewItem[]> => {
    const grouped: Record<string, ReviewItem[]> = {};
    for (const item of listing?.items ?? []) {
      grouped[item.kind] = (grouped[item.kind] ?? []).concat([item]);
    }
    return grouped;
  }, [listing]);

  const resolve = async (ids: number[], choice: string, date_target: string): Promise<void> => {
    setWorking(true);
    setProblem("");
    setMessage("");
    try {
      const result: ResolveResult = await apiPost<ResolveResult>("/api/review/resolve", { ids, choice, date_target });
      const failed: Record<number, string> = {};
      for (const failure of result.failed) {
        failed[failure.id] = failure.error;
      }
      setFailures(failed);
      setSyncSuggested(result.sync_suggested);
      setMessage(
        plural(result.resolved.length, "decision") + " applied" + (result.failed.length > 0 ? ", " + result.failed.length + " could not be applied (see below)." : "."),
      );
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    } finally {
      setWorking(false);
      await load();
      await refresh();
    }
  };

  const kinds: string[] = KIND_ORDER.filter((kind: string) => groups[kind]).concat(
    Object.keys(groups).filter((kind: string) => !KIND_ORDER.includes(kind)),
  );

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Review</h1>
          <p className="muted">Changes made on Google that are waiting for your decision. Things is not changed until you choose.</p>
        </div>
      </header>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {working ? <Notice tone="info">Applying your decision</Notice> : null}
      {message && !working ? <Notice tone={Object.keys(failures).length > 0 ? "warn" : "ok"}>{message}</Notice> : null}
      {sync_suggested && !working ? (
        <Notice
          tone="info"
          action={
            <button className="button" onClick={() => navigate("preview")}>
              Open Preview
            </button>
          }
        >
          Things was changed. The next sync carries the result over to Google.
        </Notice>
      ) : null}
      {listing && kinds.length === 0 ? (
        <div className="empty-state">
          <h2>Nothing to review</h2>
          <p>Edits, deletions and conflicts from Google will appear here.</p>
        </div>
      ) : null}
      {listing
        ? kinds.map((kind: string) => (
            <ReviewGroup
              key={kind}
              kind={kind}
              items={groups[kind]}
              listing={listing}
              list_names={listNamesFromBindings(status.bindings)}
              disabled={working || Boolean(status.current_run)}
              failures={failures}
              onResolve={resolve}
            />
          ))
        : null}
    </div>
  );
}
