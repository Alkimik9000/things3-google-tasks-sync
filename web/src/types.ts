// Shapes of the JSON the control-center API returns. Field names match the API.

export interface RunSummary {
  things_open?: number;
  in_scope?: number;
  in_scope_by_bucket?: Record<string, number>;
  excluded?: Record<string, number>;
  google_total?: number;
  google_open?: number;
  links_active?: number;
  by_kind?: Record<string, number>;
  planned?: number;
  done?: number;
  failed?: number;
  passes?: number;
  remaining_actions?: number;
  converged?: boolean;
  open_reviews?: number;
  review_waiting?: number;
  warnings?: string[];
  blocks?: SafetyBlock[];
  fingerprint?: string;
  error?: string;
  error_code?: string;
  downgraded?: boolean;
  choice?: string;
}

export interface SafetyBlock {
  code: string;
  message: string;
}

export interface Run {
  id: number;
  started_at: string;
  finished_at: string;
  mode: "dry_run" | "apply" | "review";
  trigger: string;
  status: "running" | "ok" | "partial" | "failed" | "blocked" | "cancelled";
  plan_fingerprint: string;
  summary: RunSummary;
  error: string;
  progress?: RunProgress;
}

export interface RunProgress {
  done: number;
  total: number;
  message: string;
}

export interface SyncAction {
  id: number;
  run_id: number;
  kind: string;
  change_type: string;
  things_uuid: string;
  google_id: string;
  google_list_id: string;
  title: string;
  reason: string;
  payload: Record<string, unknown>;
  status: "planned" | "done" | "failed" | "skipped";
  error: string;
  executed_at: string;
  run_mode?: string;
  run_started_at?: string;
}

export interface SyncEvent {
  id: number;
  at: string;
  run_id: number;
  level: "info" | "warning" | "error" | "progress";
  message: string;
  data: Record<string, unknown>;
}

export interface ReviewDetail {
  field?: "title" | "notes" | "due";
  things_value?: string | null;
  google_value?: string | null;
  conflict?: boolean;
  date_target?: string;
  shortened?: boolean;
  notes?: string;
  due?: string | null;
}

export interface ReviewItem {
  id: number;
  kind: string;
  things_uuid: string;
  google_id: string;
  google_list_id: string;
  title: string;
  detail: ReviewDetail;
  status: string;
  resolution: string;
  created_at: string;
}

export interface ReviewListing {
  items: ReviewItem[];
  choices: Record<string, string[]>;
  choice_labels: Record<string, string>;
}

export interface ResolveResult {
  resolved: number[];
  failed: { id: number; error: string }[];
  sync_suggested: boolean;
}

export interface GoogleStatus {
  signed_in: boolean;
  can_refresh: boolean;
  has_client_file: boolean;
  expiry: string | null;
}

export interface ScheduleStatus {
  enabled: boolean;
  interval_minutes: number;
  agent: { installed: boolean; loaded: boolean; interval_minutes: number | null; last_exit_code: number | null };
}

export interface AppStatus {
  version: string;
  current_run: Run | null;
  jobs: { running_here: boolean; start_error: string; signing_in: boolean; sign_in_error: string };
  last_run: Run | null;
  last_apply: Run | null;
  last_preview: Run | null;
  google: GoogleStatus;
  things_found: boolean;
  links_active: number;
  open_reviews: number;
  unbound_lists: string[];
  bindings: Record<string, string>;
  dry_run_default: boolean;
  settings_need_manual_sync: boolean;
  schedule: ScheduleStatus;
  next_step: string;
  last_event_id: number;
}

export interface SyncConfig {
  list_bindings: Record<string, string>;
  policy: Record<string, string>;
  area_filter_mode: string;
  area_filter_uuids: string[];
  project_filter_mode: string;
  project_filter_uuids: string[];
  tag_filter_mode: string;
  tag_filter_titles: string[];
  date_rule: string;
  notes_context: boolean;
  checklist_mode: string;
  completion_on_google: string;
  capture_date_as: string;
  translate_captured_titles: boolean;
  dry_run_default: boolean;
  max_removals: number;
  max_removal_percent: number;
  min_read_percent: number;
  backup_retention: number;
  schedule_enabled: boolean;
  schedule_interval_minutes: number;
  quiet_start: string;
  quiet_end: string;
  notify_on_attention: boolean;
  things_db_path: string;
  credentials_path: string;
  server_port: number;
}

export interface ConfigOptions {
  buckets: string[];
  bucket_labels: Record<string, string>;
  policy_choices: Record<string, string[]>;
  policy_defaults: Record<string, string>;
  date_rules: string[];
  filter_modes: string[];
  completion_modes: string[];
  capture_date_modes: string[];
  checklist_modes: string[];
}

export interface ConfigPayload {
  config: SyncConfig;
  options: ConfigOptions;
  translator_configured: boolean;
  warnings: string[];
}

export interface GoogleList {
  id: string;
  title: string;
}

export interface ThingsStructure {
  areas: { uuid: string; title: string }[];
  projects: { uuid: string; title: string; area: string }[];
  tags: string[];
}

export interface CheckResult {
  id: string;
  title: string;
  status: "ok" | "warn" | "fail";
  detail: string;
  fix: string;
  data: { links?: string[] } & Record<string, unknown>;
}

export interface BackupInfo {
  name: string;
  size: number;
  modified: number;
}

export type PageName = "dashboard" | "preview" | "review" | "history" | "logs" | "settings" | "diagnostics";

export interface MappingSample {
  things_uuid: string;
  list: string;
  title: string;
  notes: string;
  due: string | null;
  date_source: string;
  shortened: boolean;
}

export interface AppFolder {
  id: string;
  label: string;
  path: string;
}

export interface AppPaths {
  folders: AppFolder[];
  credentials_file: string;
  credentials_found: boolean;
  things_database: string;
  things_urls_enabled: boolean;
}
