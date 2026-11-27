import { KIND_LABELS, KIND_ORDER } from "./labels";
import type { RunSummary } from "./types";

const TIME_FORMAT: Intl.DateTimeFormat = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});
const CLOCK_FORMAT: Intl.DateTimeFormat = new Intl.DateTimeFormat(undefined, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

export function formatTime(iso_text: string | null | undefined): string {
  if (!iso_text) {
    return "–";
  }
  const parsed: Date = new Date(iso_text);
  return Number.isNaN(parsed.getTime()) ? iso_text : TIME_FORMAT.format(parsed);
}

export function formatClock(iso_text: string): string {
  const parsed: Date = new Date(iso_text);
  return Number.isNaN(parsed.getTime()) ? iso_text : CLOCK_FORMAT.format(parsed);
}

export function formatAgo(iso_text: string | null | undefined): string {
  if (!iso_text) {
    return "never";
  }
  const seconds: number = Math.round((Date.now() - new Date(iso_text).getTime()) / 1000);
  if (seconds < 60) {
    return "just now";
  }
  if (seconds < 3600) {
    return Math.round(seconds / 60) + " min ago";
  }
  if (seconds < 86400) {
    return Math.round(seconds / 3600) + " h ago";
  }
  return formatTime(iso_text);
}

export function formatDuration(started_at: string, finished_at: string): string {
  if (!finished_at) {
    return "–";
  }
  const seconds: number = Math.max(0, Math.round((new Date(finished_at).getTime() - new Date(started_at).getTime()) / 1000));
  return seconds < 60 ? seconds + " s" : Math.floor(seconds / 60) + " min " + (seconds % 60) + " s";
}

export function plural(count: number, singular: string, plural_form?: string): string {
  return count + " " + (count === 1 ? singular : plural_form ?? singular + "s");
}

// "168 created, 3 updated" from a run summary, in a fixed, meaningful order.
export function describeKinds(summary: RunSummary): string {
  const by_kind: Record<string, number> = summary.by_kind ?? {};
  const parts: string[] = KIND_ORDER.filter((kind: string) => by_kind[kind] > 0).map(
    (kind: string) => by_kind[kind] + " × " + KIND_LABELS[kind].charAt(0).toLowerCase() + KIND_LABELS[kind].slice(1),
  );
  return parts.length > 0 ? parts.join(", ") : "no changes";
}

export function formatBytes(size: number): string {
  return size < 1024 * 1024 ? Math.round(size / 1024) + " KB" : (size / 1024 / 1024).toFixed(1) + " MB";
}
