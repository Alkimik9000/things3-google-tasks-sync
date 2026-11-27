"""Health checks: each one names what is wrong and how to fix it."""

from __future__ import annotations

import re
import stat
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from things_sync.config.sync_config import BUCKET_LABELS, BUCKETS, SyncConfig
from things_sync.scheduler.launch_agent import LaunchAgent
from things_sync.sync_error import SyncError
from things_sync.utils import appFile, appSupportDir, nowIso, runProcess

OK: str = "ok"
WARN: str = "warn"
FAIL: str = "fail"
LEGACY_AGENT_PATTERN: "re.Pattern[str]" = re.compile(r"com\.things3\.|things3\.sync|things_sync_legacy")
LEGACY_CANCEL_PATTERN: "re.Pattern[str]" = re.compile(r"deleted/cancelled Things3 task: ([A-Za-z0-9_\-]{10,40})")


def makeResult(check_id: str, title: str, status: str, detail: str, fix: str = "", data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"id": check_id, "title": title, "status": status, "detail": detail, "fix": fix, "data": data or {}}


class Doctor:
    """Runs every check and never raises: a broken check is itself reported as a failure."""

    def __init__(self, services: Any, launch_agent: Optional[LaunchAgent] = None) -> None:
        self.services: Any = services
        self.launch_agent: LaunchAgent = launch_agent or LaunchAgent()
        self.snapshot: Any = None

    def checks(self) -> List[Callable[[], Dict[str, Any]]]:
        return [
            self.checkThingsDatabase,
            self.checkThingsApp,
            self.checkThingsUrlToken,
            self.checkGoogleClientFile,
            self.checkGoogleAccount,
            self.checkBindings,
            self.checkState,
            self.checkPermissions,
            self.checkSchedule,
            self.checkLegacyAgents,
            self.checkLegacyCancellations,
            self.checkDeadlineCopies,
        ]

    def runAll(self) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = [self.runOne(check) for check in self.checks()]
        self.services.store.setMeta("doctor_results", {"at": nowIso(), "results": results})
        return results

    def runOne(self, check: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
        try:
            return check()
        except SyncError as error:
            return makeResult(check.__name__, check.__name__, FAIL, error.message)
        except Exception as error:
            return makeResult(check.__name__, check.__name__, FAIL, "The check itself failed: " + type(error).__name__)

    # ---- Things ---------------------------------------------------------------

    def checkThingsDatabase(self) -> Dict[str, Any]:
        title: str = "Things database"
        try:
            self.snapshot = self.services.snapshotReader().read()
        except SyncError as error:
            return makeResult("things_database", title, FAIL, error.message, "Open Things 3 once, then run the checks again.")
        detail: str = str(len(self.snapshot.tasks)) + " open to-dos read."
        return makeResult("things_database", title, OK, detail, data={"open": len(self.snapshot.tasks)})

    def checkThingsApp(self) -> Dict[str, Any]:
        title: str = "Things app (lists and dates)"
        snapshot: Any = self.services.thingsReader().read()
        diagnostics: Dict[str, Any] = snapshot.diagnostics
        if not diagnostics.get("app_overlay"):
            detail: str = snapshot.warnings[0] if snapshot.warnings else "The Things app could not be read."
            fix: str = "Allow this app to control Things in System Settings > Privacy & Security > Automation."
            return makeResult("things_app", title, WARN, detail, fix)
        mismatches: int = int(diagnostics.get("date_mismatches", 0)) + int(diagnostics.get("bucket_mismatches", 0))
        detail = (
            str(diagnostics.get("app_matched", 0)) + " to-dos cross-checked between the app and the database; "
            + str(mismatches) + " disagreement(s)."
        )
        fix = "The app's values are used. If this number stays above zero, Things may have changed its database format."
        return makeResult("things_app", title, WARN if mismatches else OK, detail, fix if mismatches else "", diagnostics)

    def checkThingsUrlToken(self) -> Dict[str, Any]:
        title: str = "Things URLs (needed only to remove a deadline)"
        token: Optional[str] = self.services.snapshotReader().readAuthToken()
        if token:
            return makeResult("things_url_token", title, OK, "Enabled.")
        fix: str = "Things > Settings > General > Enable Things URLs."
        return makeResult("things_url_token", title, WARN, "Things URLs are not enabled.", fix)

    # ---- Google ---------------------------------------------------------------

    def checkGoogleClientFile(self) -> Dict[str, Any]:
        title: str = "Google OAuth client file"
        config: SyncConfig = self.services.config()
        path: Path = self.services.config_store.credentialsPath(config)
        if not path.exists():
            fix: str = "Download an OAuth client (Desktop app) from Google Cloud Console and save it as " + str(path) + "."
            return makeResult("google_client_file", title, FAIL, "Not found.", fix)
        mode: int = stat.S_IMODE(path.stat().st_mode)
        if mode & 0o077:
            return makeResult("google_client_file", title, WARN, "Readable by other users.", "Run: chmod 600 '" + str(path) + "'")
        return makeResult("google_client_file", title, OK, "Present and private.")

    def checkGoogleAccount(self) -> Dict[str, Any]:
        title: str = "Google sign-in"
        try:
            task_lists: List[Dict[str, str]] = self.services.googleClient().listTaskLists()
        except SyncError as error:
            fix: str = "Sign in again from Settings." if error.code == "reauth_required" else "Check the network and try again."
            return makeResult("google_account", title, FAIL, error.message, fix)
        return makeResult("google_account", title, OK, "Signed in; " + str(len(task_lists)) + " task lists visible.")

    def checkBindings(self) -> Dict[str, Any]:
        title: str = "List bindings"
        config: SyncConfig = self.services.config()
        unbound: List[str] = [BUCKET_LABELS[bucket] for bucket in BUCKETS if not config.list_bindings.get(bucket)]
        if len(unbound) == len(BUCKETS):
            return makeResult("bindings", title, FAIL, "No Things list is bound to a Google list.", "Choose lists in Settings.")
        try:
            known: List[str] = [task_list["id"] for task_list in self.services.googleClient().listTaskLists()]
        except SyncError:
            return makeResult("bindings", title, WARN, "Could not verify the lists on Google.", "Fix Google sign-in first.")
        missing: List[str] = [
            BUCKET_LABELS[bucket] for bucket in BUCKETS if config.list_bindings.get(bucket) and config.list_bindings[bucket] not in known
        ]
        if missing:
            detail: str = "The Google list for " + ", ".join(missing) + " no longer exists."
            return makeResult("bindings", title, FAIL, detail, "Pick another list in Settings.")
        if unbound:
            return makeResult("bindings", title, WARN, "Not synced: " + ", ".join(unbound) + ".", "Bind them in Settings if you want them mirrored.")
        return makeResult("bindings", title, OK, "All five Things lists are bound.")

    # ---- local state ----------------------------------------------------------

    def checkState(self) -> Dict[str, Any]:
        title: str = "Sync state"
        store: Any = self.services.store
        integrity: str = str(store.query("PRAGMA integrity_check")[0][0])
        if integrity != "ok":
            return makeResult("state", title, FAIL, "The state file is damaged.", "Restore a backup from Diagnostics.")
        backups: int = len(store.listBackups())
        detail: str = str(store.countLinks()) + " linked to-dos; " + str(backups) + " backup(s) kept."
        return makeResult("state", title, OK, detail)

    def checkPermissions(self) -> Dict[str, Any]:
        title: str = "Private files"
        folder: Path = appSupportDir()
        loose: List[str] = []
        for path in [folder] + [item for item in folder.iterdir() if item.is_file()]:
            if stat.S_IMODE(path.stat().st_mode) & 0o077:
                loose.append(path.name)
        if loose:
            fix: str = "Run: chmod -R go-rwx '" + str(folder) + "'"
            return makeResult("permissions", title, WARN, "Readable by other users: " + ", ".join(sorted(loose)[:5]), fix)
        return makeResult("permissions", title, OK, "Settings, state and logs are readable only by you.")

    def checkSchedule(self) -> Dict[str, Any]:
        title: str = "Background schedule"
        config: SyncConfig = self.services.config()
        status: Dict[str, Any] = self.launch_agent.status()
        if config.schedule_enabled and not status["loaded"]:
            return makeResult("schedule", title, WARN, "Switched on, but macOS has not loaded it.", "Switch the schedule off and on again in Settings.")
        if not config.schedule_enabled and status["loaded"]:
            return makeResult("schedule", title, WARN, "Switched off, but still loaded in macOS.", "Switch the schedule on and off again in Settings.")
        detail: str = ("On, every " + str(config.schedule_interval_minutes) + " minutes.") if config.schedule_enabled else "Off."
        return makeResult("schedule", title, OK, detail)

    # ---- leftovers of the previous sync tool ----------------------------------

    def checkLegacyAgents(self) -> Dict[str, Any]:
        title: str = "Old sync jobs"
        exit_code, output, _ = runProcess(["launchctl", "list"], timeout_seconds=15)
        loaded: List[str] = [line.split("\t")[-1] for line in output.splitlines() if LEGACY_AGENT_PATTERN.search(line)]
        if exit_code == 0 and loaded:
            fix: str = "Run: launchctl remove " + loaded[0]
            return makeResult("legacy_agents", title, FAIL, "Still loaded: " + ", ".join(loaded), fix)
        return makeResult("legacy_agents", title, OK, "None of the old background jobs are loaded.")

    def legacyCancelledUuids(self) -> List[str]:
        uuids: List[str] = []
        log_dir: Path = appFile("legacy-archive", "logs", "placeholder").parent
        for log_path in sorted(log_dir.glob("*.log")):
            text: str = log_path.read_text(encoding="utf-8", errors="replace")
            uuids.extend(LEGACY_CANCEL_PATTERN.findall(text))
        return sorted(set(uuids))

    def checkLegacyCancellations(self) -> Dict[str, Any]:
        title: str = "To-dos cancelled by the old sync"
        if self.snapshot is None:
            return makeResult("legacy_cancelled", title, WARN, "Things could not be read.")
        still_cancelled: List[str] = [
            things_uuid for things_uuid in self.legacyCancelledUuids() if self.snapshot.statusOf(things_uuid) == "canceled"
        ]
        if not still_cancelled:
            return makeResult("legacy_cancelled", title, OK, "None remain cancelled.")
        detail: str = (
            str(len(still_cancelled)) + " to-dos that the old tool cancelled are still cancelled in Things. "
            "This tool never changes them."
        )
        links: List[str] = ["things:///show?id=" + things_uuid for things_uuid in still_cancelled]
        fix: str = "Open each one in Things (Logbook) and mark it open again if you still need it."
        return makeResult("legacy_cancelled", title, WARN, detail, fix, {"links": links})

    def checkDeadlineCopies(self) -> Dict[str, Any]:
        title: str = "Deadlines that equal the When date"
        if self.snapshot is None:
            return makeResult("deadline_copies", title, WARN, "Things could not be read.")
        same: List[str] = [
            task.uuid
            for task in self.snapshot.tasks.values()
            if task.deadline and task.deadline == task.when_date and not task.is_repeating_template
        ]
        if not same:
            return makeResult("deadline_copies", title, OK, "None found.")
        detail: str = (
            str(len(same)) + " open to-dos have a deadline identical to their When date. The old tool created these by "
            "copying dates; some may be intentional."
        )
        links: List[str] = ["things:///show?id=" + things_uuid for things_uuid in same]
        return makeResult("deadline_copies", title, WARN, detail, "Review them in Things and remove deadlines you did not set.", {"links": links})
