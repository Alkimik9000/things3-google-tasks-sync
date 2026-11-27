"""Read-only access to the Things database through a consistent private copy."""

from __future__ import annotations

import glob
import shutil
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from things_sync.sync_error import SyncError
from things_sync.things.things_date_codec import decodeThingsDate, decodeThingsTime
from things_sync.things.things_snapshot import ThingsSnapshot
from things_sync.things.things_task import ThingsTask
from things_sync.utils import todayIso

DATABASE_GLOB: str = (
    "~/Library/Group Containers/JLMPQHK86H.com.culturedcode.ThingsMac/"
    "ThingsData-*/Things Database.thingsdatabase/main.sqlite"
)
TASK_QUERY: str = (
    "SELECT uuid, type, status, trashed, title, notes, start, startDate, deadline, reminderTime, "
    "area, project, heading, userModificationDate, rt1_recurrenceRule IS NOT NULL AS is_template FROM TMTask"
)
TYPE_TODO: int = 0
TYPE_PROJECT: int = 1
STATUS_LABELS: Dict[int, str] = {0: "open", 2: "canceled", 3: "completed"}


def statusLabel(row: Any) -> str:
    """Map database status and trash flags to one word."""
    if row["trashed"]:
        return "trashed"
    return STATUS_LABELS.get(row["status"], "open")


def deriveBucket(start: Optional[int], when_date: Optional[str], project_start: Optional[int], today: str) -> str:
    """Work out the Things list of a to-do from database columns alone."""
    if start == 0:
        return "inbox"
    if when_date:
        return "upcoming" if when_date > today else "today"
    if start == 2 or project_start == 2:
        return "someday"
    return "anytime"


class ThingsSnapshotReader:
    """Copy the live database with SQLite's backup API, then query the copy."""

    def __init__(self, database_path: Optional[Path] = None) -> None:
        self.database_path: Optional[Path] = database_path

    def locateDatabase(self) -> Path:
        """Return the configured database path or find the installed one."""
        if self.database_path is not None:
            if not self.database_path.exists():
                raise SyncError("things_unavailable", "Things database not found at " + str(self.database_path))
            return self.database_path
        matches: List[str] = sorted(glob.glob(str(Path(DATABASE_GLOB).expanduser())))
        if not matches:
            raise SyncError("things_unavailable", "No Things 3 database found on this Mac.")
        return Path(matches[0])

    def backupInto(self, source_path: Path, target_path: Path) -> None:
        """Take a transactionally consistent copy; the source is opened read-only."""
        source_uri: str = "file:" + quote(str(source_path)) + "?mode=ro"
        source: sqlite3.Connection = sqlite3.connect(source_uri, uri=True, timeout=15)
        target: sqlite3.Connection = sqlite3.connect(str(target_path))
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()

    def copyFiles(self, source_path: Path, target_path: Path) -> None:
        """Fallback: copy the database together with its WAL sidecar files."""
        shutil.copy2(source_path, target_path)
        for suffix in ["-wal", "-shm"]:
            sidecar: Path = Path(str(source_path) + suffix)
            if sidecar.exists():
                shutil.copy2(sidecar, Path(str(target_path) + suffix))

    def openCopy(self, work_dir: str) -> sqlite3.Connection:
        """Copy the database into ``work_dir`` and open the copy."""
        source_path: Path = self.locateDatabase()
        target_path: Path = Path(work_dir) / "things-copy.sqlite"
        try:
            self.backupInto(source_path, target_path)
        except sqlite3.Error:
            self.copyFiles(source_path, target_path)
        connection: sqlite3.Connection = sqlite3.connect(str(target_path))
        connection.row_factory = sqlite3.Row
        return connection

    def read(self, today: Optional[str] = None) -> ThingsSnapshot:
        """Return every open to-do plus the status of all to-dos."""
        with tempfile.TemporaryDirectory(prefix="things-sync-") as work_dir:
            try:
                connection: sqlite3.Connection = self.openCopy(work_dir)
            except (sqlite3.Error, OSError) as error:
                raise SyncError("things_unavailable", "Could not read the Things database: " + str(error))
            try:
                return self.buildSnapshot(connection, today or todayIso())
            except sqlite3.Error as error:
                raise SyncError("things_unavailable", "Unexpected Things database layout: " + str(error))
            finally:
                connection.close()

    def readAuthToken(self) -> Optional[str]:
        """Return the Things URL-scheme token; callers must never log it."""
        with tempfile.TemporaryDirectory(prefix="things-sync-") as work_dir:
            connection: sqlite3.Connection = self.openCopy(work_dir)
            try:
                row: Any = connection.execute("SELECT uriSchemeAuthenticationToken FROM TMSettings").fetchone()
            except sqlite3.Error:
                return None
            finally:
                connection.close()
        return row[0] if row and row[0] else None

    def buildSnapshot(self, connection: sqlite3.Connection, today: str) -> ThingsSnapshot:
        rows: Dict[str, Any] = {row["uuid"]: row for row in connection.execute(TASK_QUERY)}
        area_titles: Dict[str, str] = {
            row["uuid"]: row["title"] or "" for row in connection.execute("SELECT uuid, title FROM TMArea")
        }
        tags_by_task: Dict[str, List[str]] = self.loadTags(connection)
        checklist_by_task: Dict[str, List[Dict[str, Any]]] = self.loadChecklists(connection)
        snapshot: ThingsSnapshot = ThingsSnapshot()
        for uuid, row in rows.items():
            if row["type"] != TYPE_TODO:
                continue
            snapshot.status_by_uuid[uuid] = statusLabel(row)
            if snapshot.status_by_uuid[uuid] == "open":
                snapshot.tasks[uuid] = self.buildTask(row, rows, area_titles, tags_by_task, checklist_by_task, today)
        snapshot.areas = [{"uuid": uuid, "title": title} for uuid, title in sorted(area_titles.items(), key=lambda p: p[1])]
        snapshot.projects = self.listProjects(rows, area_titles)
        snapshot.tags = sorted({title for titles in tags_by_task.values() for title in titles} | self.allTags(connection))
        snapshot.diagnostics["db_open_count"] = len(snapshot.tasks)
        return snapshot

    def loadTags(self, connection: sqlite3.Connection) -> Dict[str, List[str]]:
        tags_by_task: Dict[str, List[str]] = {}
        query: str = "SELECT tt.tasks AS task, t.title AS title FROM TMTaskTag tt JOIN TMTag t ON t.uuid = tt.tags"
        for row in connection.execute(query):
            tags_by_task.setdefault(row["task"], []).append(row["title"] or "")
        return {task: sorted(titles) for task, titles in tags_by_task.items()}

    def allTags(self, connection: sqlite3.Connection) -> set:
        return {row["title"] or "" for row in connection.execute("SELECT title FROM TMTag")}

    def loadChecklists(self, connection: sqlite3.Connection) -> Dict[str, List[Dict[str, Any]]]:
        checklist_by_task: Dict[str, List[Dict[str, Any]]] = {}
        query: str = 'SELECT uuid, task, title, status FROM TMChecklistItem ORDER BY task, "index"'
        for row in connection.execute(query):
            item: Dict[str, Any] = {"uuid": row["uuid"], "title": row["title"] or "", "done": row["status"] == 3}
            checklist_by_task.setdefault(row["task"], []).append(item)
        return checklist_by_task

    def listProjects(self, rows: Dict[str, Any], area_titles: Dict[str, str]) -> List[Dict[str, str]]:
        projects: List[Dict[str, str]] = []
        for uuid, row in rows.items():
            if row["type"] == TYPE_PROJECT and statusLabel(row) == "open":
                projects.append({"uuid": uuid, "title": row["title"] or "", "area": area_titles.get(row["area"] or "", "")})
        return sorted(projects, key=lambda project: project["title"])

    def buildTask(
        self,
        row: Any,
        rows: Dict[str, Any],
        area_titles: Dict[str, str],
        tags_by_task: Dict[str, List[str]],
        checklist_by_task: Dict[str, List[Dict[str, Any]]],
        today: str,
    ) -> ThingsTask:
        heading_row: Any = rows.get(row["heading"]) if row["heading"] else None
        project_uuid: Optional[str] = row["project"] or (heading_row["project"] if heading_row is not None else None)
        project_row: Any = rows.get(project_uuid) if project_uuid else None
        area_uuid: Optional[str] = row["area"] or (project_row["area"] if project_row is not None else None)
        when_date: Optional[str] = decodeThingsDate(row["startDate"])
        project_start: Optional[int] = project_row["start"] if project_row is not None else None
        parents: List[Any] = [parent for parent in [heading_row, project_row] if parent is not None]
        return ThingsTask(
            uuid=row["uuid"],
            title=row["title"] or "",
            notes=row["notes"] or "",
            bucket=deriveBucket(row["start"], when_date, project_start, today),
            when_date=when_date,
            deadline=decodeThingsDate(row["deadline"]),
            reminder_time=decodeThingsTime(row["reminderTime"]),
            project_uuid=project_uuid,
            project_title=(project_row["title"] or "") if project_row is not None else "",
            area_uuid=area_uuid,
            area_title=area_titles.get(area_uuid or "", ""),
            heading_title=(heading_row["title"] or "") if heading_row is not None else "",
            tags=tags_by_task.get(row["uuid"], []),
            checklist=checklist_by_task.get(row["uuid"], []),
            is_repeating_template=bool(row["is_template"]),
            parent_inactive=any(statusLabel(parent) != "open" for parent in parents),
            modified=float(row["userModificationDate"] or 0.0),
        )
