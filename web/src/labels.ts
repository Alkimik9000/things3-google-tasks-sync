// All wording shown for machine codes lives here, so the screens stay consistent.

export const KIND_LABELS: Record<string, string> = {
  google_create: "Create on Google",
  google_update: "Update on Google",
  google_move: "Move on Google",
  google_complete: "Complete on Google",
  google_remove: "Remove from Google",
  google_checklist: "Update subtasks on Google",
  link_adopt: "Link existing Google task",
  link_close: "Stop tracking",
  things_complete: "Complete in Things",
  things_capture: "Add to Things Inbox",
  things_update: "Update in Things",
  things_reopen: "Reopen in Things",
  review: "Needs your review",
};

export const KIND_TONES: Record<string, string> = {
  google_create: "add",
  google_update: "change",
  google_move: "change",
  google_complete: "done",
  google_remove: "remove",
  google_checklist: "change",
  link_adopt: "neutral",
  link_close: "neutral",
  things_complete: "things",
  things_capture: "things",
  things_update: "things",
  things_reopen: "things",
  review: "review",
};

export const KIND_ORDER: string[] = [
  "review",
  "things_complete",
  "things_capture",
  "things_update",
  "things_reopen",
  "google_remove",
  "google_complete",
  "google_create",
  "google_update",
  "google_move",
  "google_checklist",
  "link_adopt",
  "link_close",
];

export const REVIEW_KIND_LABELS: Record<string, string> = {
  in_edit_title: "Title edited on Google",
  in_edit_notes: "Notes edited on Google",
  in_edit_date: "Date edited on Google",
  conflict: "Changed in both places",
  in_complete: "Completed on Google",
  in_delete: "Deleted on Google",
  in_reopen: "Unchecked on Google",
  in_capture: "New on Google",
  leftover: "Already on Google before the first sync",
  duplicate: "Duplicate on Google",
};

export const REVIEW_KIND_HELP: Record<string, string> = {
  in_edit_title: "The title was changed on Google. Things has not been changed.",
  in_edit_notes: "The notes were changed on Google. Things has not been changed.",
  in_edit_date: "The date was changed on Google. Things has not been changed.",
  conflict: "The same field was changed in Things and on Google since the last sync.",
  in_complete: "Checked off on Google while still open in Things.",
  in_delete: "The Google task is gone (deleted, or moved to a list that is not synced). The to-do is still open in Things and has not been touched.",
  in_reopen: "Completed in Things, then unchecked on Google.",
  in_capture: "A task that was created on Google.",
  leftover: "These were in your Google lists before this tool first synced them. Nothing has been done with them.",
  duplicate: "A second Google copy of a to-do that is already mirrored.",
};

export const POLICY_LABELS: Record<string, string> = {
  out_create: "New to-do in Things",
  out_update: "To-do edited in Things",
  out_move: "To-do moved to another Things list",
  out_complete: "To-do completed in Things",
  out_remove: "To-do cancelled, trashed or no longer in scope",
  in_complete: "Task checked off on Google",
  in_capture: "New task created on Google",
  in_edit_title: "Title edited on Google",
  in_edit_notes: "Notes edited on Google",
  in_edit_date: "Date edited on Google",
  in_reopen: "Completed task unchecked on Google",
  in_delete: "Task deleted on Google",
  conflict: "Same field changed in both places",
};

export const POLICY_CHOICE_LABELS: Record<string, Record<string, string>> = {
  out: { auto: "Mirror to Google", ignore: "Do nothing" },
  in: { auto: "Apply to Things", queue: "Ask me in Review", ignore: "Things wins (undo on Google)" },
  in_capture: { auto: "Add to Things Inbox", queue: "Ask me in Review", ignore: "Leave on Google" },
  in_delete: { queue: "Ask me in Review", ignore: "Things wins (put it back)" },
  in_reopen: { queue: "Ask me in Review", ignore: "Things wins (complete again)" },
  conflict: { queue: "Ask me in Review", ignore: "Things wins" },
};

export const DATE_RULE_LABELS: Record<string, string> = {
  deadline_else_when: "Deadline, or the When date if there is no deadline",
  deadline_only: "Deadline only",
  when_only: "When date only",
  none: "No date",
};

export const CHECKLIST_LABELS: Record<string, string> = {
  notes: "As lines in the Google notes",
  subtasks: "As Google subtasks (one-way)",
  off: "Don't include",
};

export const COMPLETION_LABELS: Record<string, string> = {
  complete: "Check it off on Google",
  remove: "Delete it from Google",
};

export const CAPTURE_DATE_LABELS: Record<string, string> = {
  note: "Keep it as a line in the notes",
  deadline: "Set it as the deadline",
  when: "Set it as the When date",
};

export const FILTER_MODE_LABELS: Record<string, string> = {
  all: "All",
  include: "Only the selected",
  exclude: "All except the selected",
};

export const EXCLUDED_LABELS: Record<string, string> = {
  repeating_template: "Repeating templates (never synced)",
  inactive_project: "Inside a trashed, completed or cancelled project",
  list_not_synced: "In a Things list that is not bound to a Google list",
  area_filtered: "Excluded by the area filter",
  project_filtered: "Excluded by the project filter",
  tag_filtered: "Excluded by the tag filter",
  unlinked_by_user: "Sync stopped by you in Review",
};

export const RUN_STATUS_LABELS: Record<string, string> = {
  running: "Running",
  ok: "Succeeded",
  partial: "Finished with errors",
  failed: "Failed",
  blocked: "Stopped by a safety check",
  cancelled: "Cancelled",
};

export const MODE_LABELS: Record<string, string> = {
  dry_run: "Preview",
  apply: "Sync",
  review: "Review decision",
};

export const TRIGGER_LABELS: Record<string, string> = {
  manual: "Control center",
  cli: "Command line",
  schedule: "Schedule",
};

export const FIELD_LABELS: Record<string, string> = {
  title: "Title",
  notes: "Notes",
  due: "Date",
  status: "Status",
};

export function policyChoiceLabel(change_type: string, choice: string): string {
  const group: string = change_type.startsWith("out_") ? "out" : change_type in POLICY_CHOICE_LABELS ? change_type : "in";
  return POLICY_CHOICE_LABELS[group][choice] ?? choice;
}
