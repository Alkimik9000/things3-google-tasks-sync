import { useCallback, useEffect, useState } from "react";
import { Notice } from "./components/Notice";
import { RunBanner } from "./components/RunBanner";
import { useStatus } from "./hooks/useStatus";
import { DashboardPage } from "./pages/DashboardPage";
import { DiagnosticsPage } from "./pages/DiagnosticsPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LogsPage } from "./pages/LogsPage";
import { PreviewPage } from "./pages/PreviewPage";
import { ReviewPage } from "./pages/ReviewPage";
import { SettingsPage } from "./pages/SettingsPage";
import type { AppStatus, PageName } from "./types";

export interface PageProps {
  status: AppStatus;
  refresh: () => Promise<void>;
  navigate: (page: PageName) => void;
}

const PAGES: { name: PageName; label: string }[] = [
  { name: "dashboard", label: "Dashboard" },
  { name: "preview", label: "Preview" },
  { name: "review", label: "Review" },
  { name: "history", label: "History" },
  { name: "logs", label: "Logs" },
  { name: "settings", label: "Settings" },
  { name: "diagnostics", label: "Diagnostics" },
];

function pageFromHash(): PageName {
  const name: string = window.location.hash.replace("#", "");
  const known: boolean = PAGES.some((page) => page.name === name);
  return known ? (name as PageName) : "dashboard";
}

function renderPage(page: PageName, props: PageProps): JSX.Element {
  switch (page) {
    case "preview":
      return <PreviewPage {...props} />;
    case "review":
      return <ReviewPage {...props} />;
    case "history":
      return <HistoryPage {...props} />;
    case "logs":
      return <LogsPage {...props} />;
    case "settings":
      return <SettingsPage {...props} />;
    case "diagnostics":
      return <DiagnosticsPage {...props} />;
    default:
      return <DashboardPage {...props} />;
  }
}

export function App(): JSX.Element {
  const { status, error, refresh } = useStatus();
  const [page, setPage] = useState<PageName>(pageFromHash());

  useEffect((): (() => void) => {
    const onHashChange = (): void => setPage(pageFromHash());
    window.addEventListener("hashchange", onHashChange);
    return (): void => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const navigate = useCallback((next: PageName): void => {
    window.location.hash = next;
  }, []);

  return (
    <div className="shell">
      <nav className="sidebar" aria-label="Sections">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            ⇄
          </span>
          <span>Things Sync</span>
        </div>
        <ul>
          {PAGES.map((item) => (
            <li key={item.name}>
              <a href={"#" + item.name} className={"nav-link" + (page === item.name ? " nav-on" : "")} aria-current={page === item.name ? "page" : undefined}>
                <span>{item.label}</span>
                {item.name === "review" && status && status.open_reviews > 0 ? (
                  <span className="badge" aria-label={status.open_reviews + " waiting"}>
                    {status.open_reviews}
                  </span>
                ) : null}
              </a>
            </li>
          ))}
        </ul>
        <p className="sidebar-foot">{status ? "Version " + status.version : ""}</p>
      </nav>
      <main className="main">
        {error ? (
          <Notice tone="error" title="Lost contact with the control center">
            {error}
          </Notice>
        ) : null}
        {status ? (
          <>
            <RunBanner status={status} onChange={refresh} />
            {renderPage(page, { status, refresh, navigate })}
          </>
        ) : error ? null : (
          <p className="muted">Loading</p>
        )}
      </main>
    </div>
  );
}
