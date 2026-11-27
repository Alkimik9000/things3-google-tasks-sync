import { Fragment, useMemo, useState } from "react";
import { FIELD_LABELS, KIND_LABELS, KIND_ORDER, KIND_TONES, REVIEW_KIND_LABELS } from "../labels";
import type { SyncAction } from "../types";

const PAGE_SIZE: number = 100;

interface ActionTableProps {
  actions: SyncAction[];
  list_names: Record<string, string>;
  show_status: boolean;
}

function countKinds(actions: SyncAction[]): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const action of actions) {
    counts[action.kind] = (counts[action.kind] ?? 0) + 1;
  }
  return counts;
}

function describeTarget(action: SyncAction, list_names: Record<string, string>): string {
  const to_list: unknown = action.payload["to_list"];
  if (typeof to_list === "string") {
    return (list_names[action.google_list_id] ?? "?") + " → " + (list_names[to_list] ?? "?");
  }
  return list_names[action.google_list_id] ?? "";
}

function describeReason(action: SyncAction): string {
  if (action.kind === "review") {
    return REVIEW_KIND_LABELS[action.change_type] ?? action.reason;
  }
  return action.reason;
}

interface ChecklistChange {
  item_uuid?: string;
  google_id?: string;
  title?: string;
  done?: boolean;
}

function describeChecklistUpdate(change: ChecklistChange): string {
  const parts: string[] = [];
  if (typeof change.title === "string") {
    parts.push("rename to “" + change.title + "”");
  }
  if (typeof change.done === "boolean") {
    parts.push(change.done ? "tick" : "untick");
  }
  return parts.join(", ");
}

// What a "subtasks" action will do, item by item.
function ChecklistDetail({ action }: { action: SyncAction }): JSX.Element {
  const created: ChecklistChange[] = (action.payload["create"] as ChecklistChange[]) ?? [];
  const updated: ChecklistChange[] = (action.payload["update"] as ChecklistChange[]) ?? [];
  const removed: string[] = (action.payload["remove"] as string[]) ?? [];
  return (
    <ul className="plain-list">
      {created.map((item: ChecklistChange) => (
        <li key={"create-" + item.item_uuid} dir="auto">
          Add subtask: {item.title}
          {item.done ? " (already ticked in Things)" : ""}
        </li>
      ))}
      {updated.map((change: ChecklistChange) => (
        <li key={"update-" + change.google_id} dir="auto">
          Update a subtask: {describeChecklistUpdate(change)}
        </li>
      ))}
      {removed.length > 0 ? <li>Remove {removed.length === 1 ? "1 subtask" : removed.length + " subtasks"} that the Things checklist no longer has</li> : null}
    </ul>
  );
}

function ActionIds({ action }: { action: SyncAction }): JSX.Element {
  return (
    <p className="muted small">
      {action.things_uuid ? "Things id " + action.things_uuid : ""}
      {action.things_uuid && action.google_id ? " · " : ""}
      {action.google_id ? "Google id " + action.google_id : ""}
    </p>
  );
}

function ActionDetail({ action }: { action: SyncAction }): JSX.Element {
  if (action.kind === "google_checklist") {
    return (
      <div className="action-detail">
        <ChecklistDetail action={action} />
        {action.error ? <p className="error-text">Error: {action.error}</p> : null}
        <ActionIds action={action} />
      </div>
    );
  }
  const content: Record<string, unknown> = (action.payload["content"] as Record<string, unknown>) ?? {};
  const fields: Record<string, unknown> = (action.payload["fields"] as Record<string, unknown>) ?? {};
  const values: Record<string, unknown> = { ...content, ...fields };
  const names: string[] = Object.keys(values);
  return (
    <div className="action-detail">
      {names.length === 0 ? <p className="muted">No field values are involved in this change.</p> : null}
      {names.map((name: string) => (
        <div key={name} className="detail-row">
          <span className="detail-name">{FIELD_LABELS[name] ?? name}</span>
          <pre className="detail-value" dir="auto">
            {typeof values[name] === "string" ? (values[name] as string) : JSON.stringify(values[name])}
          </pre>
        </div>
      ))}
      {action.error ? <p className="error-text">Error: {action.error}</p> : null}
      <ActionIds action={action} />
    </div>
  );
}

// The list of planned or executed changes, filterable by kind and by text.
export function ActionTable({ actions, list_names, show_status }: ActionTableProps): JSX.Element {
  const [kind_filter, setKindFilter] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [open_id, setOpenId] = useState<number | null>(null);
  const [limit, setLimit] = useState<number>(PAGE_SIZE);

  const counts: Record<string, number> = useMemo(() => countKinds(actions), [actions]);
  const kinds: string[] = KIND_ORDER.filter((kind: string) => counts[kind] > 0);
  const needle: string = search.trim().toLowerCase();
  const visible: SyncAction[] = useMemo(
    () =>
      actions.filter(
        (action: SyncAction) =>
          (kind_filter === "" || action.kind === kind_filter) &&
          (needle === "" || action.title.toLowerCase().includes(needle) || action.reason.toLowerCase().includes(needle)),
      ),
    [actions, kind_filter, needle],
  );

  return (
    <div>
      <div className="toolbar">
        <div className="chips" role="group" aria-label="Filter by kind of change">
          <button type="button" className={"chip" + (kind_filter === "" ? " chip-on" : "")} onClick={() => setKindFilter("")}>
            All {actions.length}
          </button>
          {kinds.map((kind: string) => (
            <button
              key={kind}
              type="button"
              className={"chip tone-" + KIND_TONES[kind] + (kind_filter === kind ? " chip-on" : "")}
              onClick={() => setKindFilter(kind_filter === kind ? "" : kind)}
            >
              {KIND_LABELS[kind]} {counts[kind]}
            </button>
          ))}
        </div>
        <input
          type="search"
          className="input"
          placeholder="Filter by title"
          aria-label="Filter changes by title"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      <div className="table-wrap">
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Change</th>
              <th scope="col">To-do</th>
              <th scope="col">Why</th>
              <th scope="col">Google list</th>
              {show_status ? <th scope="col">Result</th> : null}
            </tr>
          </thead>
          <tbody>
            {visible.slice(0, limit).map((action: SyncAction) => (
              <Fragment key={action.id}>
                <tr className={action.status === "failed" ? "row-failed" : ""}>
                  <td>
                    <span className={"tag tone-" + KIND_TONES[action.kind]}>{KIND_LABELS[action.kind] ?? action.kind}</span>
                  </td>
                  <td>
                    <button
                      type="button"
                      className="link-button title-cell"
                      aria-expanded={open_id === action.id}
                      onClick={() => setOpenId(open_id === action.id ? null : action.id)}
                    >
                      <span dir="auto">{action.title || "(untitled)"}</span>
                    </button>
                  </td>
                  <td>{describeReason(action)}</td>
                  <td>{describeTarget(action, list_names)}</td>
                  {show_status ? (
                    <td>
                      <span className={"status-text status-" + action.status}>
                        {action.status === "done" ? "Done" : action.status === "failed" ? "Failed" : "Not run"}
                      </span>
                    </td>
                  ) : null}
                </tr>
                {open_id === action.id ? (
                  <tr className="detail-tr">
                    <td colSpan={show_status ? 5 : 4}>
                      <ActionDetail action={action} />
                    </td>
                  </tr>
                ) : null}
              </Fragment>
            ))}
          </tbody>
        </table>
        {visible.length === 0 ? <p className="empty">No changes match this filter.</p> : null}
      </div>
      {visible.length > limit ? (
        <button type="button" className="button" onClick={() => setLimit(limit + PAGE_SIZE)}>
          Show {Math.min(PAGE_SIZE, visible.length - limit)} more of {visible.length}
        </button>
      ) : null}
    </div>
  );
}
