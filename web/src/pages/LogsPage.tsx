import { useEffect, useRef, useState } from "react";
import { apiGet, errorMessage } from "../api";
import type { PageProps } from "../App";
import { Notice } from "../components/Notice";
import { formatTime } from "../format";
import type { SyncEvent } from "../types";

const MAX_LINES: number = 2000;
const INITIAL_LINES: number = 300;
const LEVELS: { value: string; label: string }[] = [
  { value: "", label: "Everything" },
  { value: "warning", label: "Warnings and errors" },
  { value: "error", label: "Errors only" },
];

function matches(event: SyncEvent, level: string, needle: string): boolean {
  if (event.level === "progress") {
    return false;
  }
  if (level === "error" && event.level !== "error") {
    return false;
  }
  if (level === "warning" && event.level === "info") {
    return false;
  }
  return needle === "" || event.message.toLowerCase().includes(needle);
}

export function LogsPage(_props: PageProps): JSX.Element {
  const [events, setEvents] = useState<SyncEvent[]>([]);
  const [level, setLevel] = useState<string>("");
  const [search, setSearch] = useState<string>("");
  const [paused, setPaused] = useState<boolean>(false);
  const [live, setLive] = useState<boolean>(false);
  const [problem, setProblem] = useState<string>("");
  const paused_ref = useRef<boolean>(false);
  const held = useRef<SyncEvent[]>([]);
  const end_ref = useRef<HTMLLIElement | null>(null);
  paused_ref.current = paused;

  useEffect((): (() => void) => {
    let source: EventSource | null = null;
    let closed: boolean = false;

    const append = (incoming: SyncEvent[]): void => {
      setEvents((current: SyncEvent[]) => current.concat(incoming).slice(-MAX_LINES));
    };

    const openStream = (after_id: number): void => {
      source = new EventSource("/api/events/stream?after=" + after_id);
      source.onopen = (): void => setLive(true);
      source.onerror = (): void => setLive(false);
      source.onmessage = (message: MessageEvent<string>): void => {
        const event: SyncEvent = JSON.parse(message.data) as SyncEvent;
        if (paused_ref.current) {
          held.current.push(event);
        } else {
          append([event]);
        }
      };
    };

    apiGet<{ events: SyncEvent[] }>("/api/events?newest=1&limit=" + INITIAL_LINES)
      .then((result) => {
        if (closed) {
          return;
        }
        const oldest_first: SyncEvent[] = result.events.slice().reverse();
        setEvents(oldest_first);
        openStream(oldest_first.length > 0 ? oldest_first[oldest_first.length - 1].id : 0);
      })
      .catch((caught: unknown) => setProblem(errorMessage(caught)));

    return (): void => {
      closed = true;
      source?.close();
    };
  }, []);

  useEffect((): void => {
    if (!paused && held.current.length > 0) {
      const waiting: SyncEvent[] = held.current;
      held.current = [];
      setEvents((current: SyncEvent[]) => current.concat(waiting).slice(-MAX_LINES));
    }
  }, [paused]);

  useEffect((): void => {
    if (!paused) {
      end_ref.current?.scrollIntoView({ block: "nearest" });
    }
  }, [events, paused]);

  const needle: string = search.trim().toLowerCase();
  const visible: SyncEvent[] = events.filter((event: SyncEvent) => matches(event, level, needle));

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Logs</h1>
          <p className="muted">
            <span className={"dot " + (live ? "dot-ok" : "dot-off")} aria-hidden="true" /> {live ? "Live" : "Reconnecting"}
            {paused ? " · paused" : ""}
          </p>
        </div>
        <div className="button-row">
          <button className="button" onClick={() => setPaused(!paused)} aria-pressed={paused}>
            {paused ? "Resume" : "Pause"}
          </button>
          <a className="button" href="/api/logs/export" download>
            Export
          </a>
        </div>
      </header>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      <div className="toolbar">
        <label className="inline-field">
          <span>Show</span>
          <select className="input" value={level} onChange={(event) => setLevel(event.target.value)}>
            {LEVELS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <input
          type="search"
          className="input"
          placeholder="Search the log"
          aria-label="Search the log"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      </div>
      <ol className="log log-tall" aria-live="off">
        {visible.map((event: SyncEvent) => (
          <li key={event.id} className={"log-line log-" + event.level}>
            <time>{formatTime(event.at)}</time>
            {event.run_id > 0 ? <span className="log-run">run {event.run_id}</span> : <span className="log-run" />}
            <span dir="auto">{event.message}</span>
          </li>
        ))}
        <li ref={end_ref} aria-hidden="true" />
      </ol>
      {visible.length === 0 ? <p className="empty">No log lines match.</p> : null}
    </div>
  );
}
