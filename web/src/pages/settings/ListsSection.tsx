import type { GoogleList } from "../../types";
import type { SectionProps } from "./sectionProps";

interface ListsSectionProps extends SectionProps {
  google_lists: GoogleList[] | null;
  lists_problem: string;
  busy: boolean;
  onBind: (create_missing: boolean) => void;
}

function missingNames(props: ListsSectionProps): string[] {
  const titles: string[] = (props.google_lists ?? []).map((list: GoogleList) => list.title.trim().toLowerCase());
  return props.options.buckets
    .filter((bucket: string) => !props.config.list_bindings[bucket])
    .map((bucket: string) => props.options.bucket_labels[bucket])
    .filter((label: string) => !titles.includes(label.toLowerCase()));
}

export function ListsSection(props: ListsSectionProps): JSX.Element {
  const { config, options, errors, google_lists, lists_problem, busy } = props;
  const known_ids: string[] = (google_lists ?? []).map((list: GoogleList) => list.id);
  const unbound: string[] = options.buckets.filter((bucket: string) => !config.list_bindings[bucket]);
  const missing: string[] = google_lists ? missingNames(props) : [];

  const bind = (bucket: string, list_id: string): void => {
    props.update({ list_bindings: { ...config.list_bindings, [bucket]: list_id } });
  };

  return (
    <section className="card" aria-labelledby="lists-title">
      <h2 id="lists-title">Lists</h2>
      <p className="muted">Each Things list is mirrored into the Google list you choose. A Things list set to “Not synced” stays on this Mac only.</p>
      {lists_problem ? <p className="error-text">Google lists could not be loaded. {lists_problem}</p> : null}
      <div className="binding-grid">
        {options.buckets.map((bucket: string) => {
          const bound: string = config.list_bindings[bucket] ?? "";
          const vanished: boolean = bound !== "" && google_lists !== null && !known_ids.includes(bound);
          return (
            <label key={bucket} className="binding-row">
              <span className="field-label">{options.bucket_labels[bucket]}</span>
              <span aria-hidden="true">→</span>
              <select className="input" value={bound} disabled={google_lists === null} onChange={(event) => bind(bucket, event.target.value)}>
                <option value="">Not synced</option>
                {vanished ? <option value={bound}>(a list that no longer exists)</option> : null}
                {(google_lists ?? []).map((list: GoogleList) => (
                  <option key={list.id} value={list.id}>
                    {list.title}
                  </option>
                ))}
              </select>
            </label>
          );
        })}
      </div>
      {errors.list_bindings ? (
        <span className="field-error" role="alert">
          {errors.list_bindings}
        </span>
      ) : null}
      {unbound.length > 0 && google_lists ? (
        <div className="button-row">
          <button className="button" disabled={busy} onClick={() => props.onBind(false)}>
            Match unbound lists by name
          </button>
          {missing.length > 0 ? (
            <button className="button" disabled={busy} onClick={() => props.onBind(true)}>
              Create on Google: {missing.join(", ")}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
