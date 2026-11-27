"""SQLite store for links, run history, the action journal, the review queue and logs."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from things_sync.store.sync_link import STATE_ACTIVE, STATE_CLOSED, SyncLink
from things_sync.sync_error import SyncError
from things_sync.utils import appFile, ensurePrivateDir, nowIso, redactSecrets

SCHEMA_PATH: Path = Path(__file__).resolve().parent / "schema.sql"
MAX_EVENTS: int = 20000
SYNC_TABLES: List[str] = ["links", "review_items"]
SYNC_META_KEYS: List[str] = ["baselined_lists", "last_in_scope_count", "approved_config_hash"]


def toJson(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def fromJson(text: Optional[str], default: Any) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except ValueError:
        return default


def linkFromRow(row: Any) -> SyncLink:
    return SyncLink(
        things_uuid=row["things_uuid"],
        google_id=row["google_id"],
        google_list_id=row["google_list_id"],
        sent=fromJson(row["sent_json"], {}),
        echo=fromJson(row["echo_json"], {}),
        date_source=row["date_source"],
        state=row["state"],
        closed_reason=row["closed_reason"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def decodeRow(row: Any, json_fields: Dict[str, str]) -> Dict[str, Any]:
    """Turn a row into a dict, decoding ``*_json`` columns into plain keys."""
    record: Dict[str, Any] = dict(row)
    for column, key in json_fields.items():
        record[key] = fromJson(record.pop(column, None), {})
    return record


class StateStore:
    """One connection guarded by a lock, so the server and a run can share it."""

    def __init__(self, database_path: Optional[Path] = None) -> None:
        self.database_path: Path = database_path or appFile("state.sqlite")
        ensurePrivateDir(self.database_path.parent)
        self.lock: threading.RLock = threading.RLock()
        self.connection: sqlite3.Connection = self.connect()

    def connect(self) -> sqlite3.Connection:
        connection: sqlite3.Connection = sqlite3.connect(
            str(self.database_path), check_same_thread=False, isolation_level=None, timeout=30
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.database_path.chmod(0o600)
        return connection

    def close(self) -> None:
        with self.lock:
            self.connection.close()

    def query(self, sql: str, parameters: Sequence[Any] = ()) -> List[Any]:
        with self.lock:
            return self.connection.execute(sql, tuple(parameters)).fetchall()

    def write(self, sql: str, parameters: Sequence[Any] = ()) -> int:
        with self.lock:
            cursor: sqlite3.Cursor = self.connection.execute(sql, tuple(parameters))
            return int(cursor.lastrowid or 0)

    # ---- meta -----------------------------------------------------------------

    def getMeta(self, key: str, default: Any = None) -> Any:
        rows: List[Any] = self.query("SELECT value FROM meta WHERE key = ?", [key])
        return fromJson(rows[0]["value"], default) if rows else default

    def setMeta(self, key: str, value: Any) -> None:
        self.write(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [key, toJson(value)],
        )

    def baselinedLists(self) -> List[str]:
        return list(self.getMeta("baselined_lists", []))

    def markBaselined(self, list_ids: Sequence[str]) -> None:
        merged: List[str] = sorted(set(self.baselinedLists()) | set(list_ids))
        self.setMeta("baselined_lists", merged)

    # ---- links ----------------------------------------------------------------

    def listLinks(self, state: Optional[str] = None) -> List[SyncLink]:
        if state is None:
            return [linkFromRow(row) for row in self.query("SELECT * FROM links")]
        return [linkFromRow(row) for row in self.query("SELECT * FROM links WHERE state = ?", [state])]

    def getLink(self, things_uuid: str) -> Optional[SyncLink]:
        rows: List[Any] = self.query("SELECT * FROM links WHERE things_uuid = ?", [things_uuid])
        return linkFromRow(rows[0]) if rows else None

    def getLinkByGoogleId(self, google_id: str) -> Optional[SyncLink]:
        rows: List[Any] = self.query(
            "SELECT * FROM links WHERE google_id = ? ORDER BY state = 'active' DESC, updated_at DESC", [google_id]
        )
        return linkFromRow(rows[0]) if rows else None

    def saveLink(self, link: SyncLink) -> None:
        moment: str = nowIso()
        link.created_at = link.created_at or moment
        link.updated_at = moment
        self.write(
            "INSERT INTO links (things_uuid, google_id, google_list_id, sent_json, echo_json, date_source, state, "
            "closed_reason, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(things_uuid) DO UPDATE SET google_id = excluded.google_id, "
            "google_list_id = excluded.google_list_id, sent_json = excluded.sent_json, echo_json = excluded.echo_json, "
            "date_source = excluded.date_source, state = excluded.state, closed_reason = excluded.closed_reason, "
            "updated_at = excluded.updated_at",
            [
                link.things_uuid,
                link.google_id,
                link.google_list_id,
                toJson(link.sent),
                toJson(link.echo),
                link.date_source,
                link.state,
                link.closed_reason,
                link.created_at,
                link.updated_at,
            ],
        )

    def closeLink(self, things_uuid: str, reason: str, state: str = STATE_CLOSED) -> None:
        self.write(
            "UPDATE links SET state = ?, closed_reason = ?, updated_at = ? WHERE things_uuid = ?",
            [state, reason, nowIso(), things_uuid],
        )

    def countLinks(self) -> int:
        return int(self.query("SELECT COUNT(*) AS n FROM links WHERE state = ?", [STATE_ACTIVE])[0]["n"])

    # ---- runs -----------------------------------------------------------------

    def startRun(self, mode: str, trigger: str, config_hash: str) -> int:
        return self.write(
            "INSERT INTO runs (started_at, mode, trigger, config_hash) VALUES (?, ?, ?, ?)",
            [nowIso(), mode, trigger, config_hash],
        )

    def finishRun(self, run_id: int, status: str, summary: Dict[str, Any], error: str = "", fingerprint: str = "") -> None:
        self.write(
            "UPDATE runs SET finished_at = ?, status = ?, summary_json = ?, error = ?, plan_fingerprint = ? WHERE id = ?",
            [nowIso(), status, toJson(summary), redactSecrets(error), fingerprint, run_id],
        )

    def getRun(self, run_id: int) -> Optional[Dict[str, Any]]:
        rows: List[Any] = self.query("SELECT * FROM runs WHERE id = ?", [run_id])
        return decodeRow(rows[0], {"summary_json": "summary"}) if rows else None

    def listRuns(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        rows: List[Any] = self.query("SELECT * FROM runs ORDER BY id DESC LIMIT ? OFFSET ?", [limit, offset])
        return [decodeRow(row, {"summary_json": "summary"}) for row in rows]

    def lastRun(self, mode: Optional[str] = None) -> Optional[Dict[str, Any]]:
        sql: str = "SELECT * FROM runs WHERE status != 'running'"
        parameters: List[Any] = []
        if mode:
            sql += " AND mode = ?"
            parameters.append(mode)
        rows: List[Any] = self.query(sql + " ORDER BY id DESC LIMIT 1", parameters)
        return decodeRow(rows[0], {"summary_json": "summary"}) if rows else None

    def currentRun(self) -> Optional[Dict[str, Any]]:
        rows: List[Any] = self.query("SELECT * FROM runs WHERE status = 'running' ORDER BY id DESC LIMIT 1")
        return decodeRow(rows[0], {"summary_json": "summary"}) if rows else None

    def runProgress(self, run_id: int) -> Dict[str, Any]:
        """Latest progress counters and the latest log line of one run."""
        progress_rows: List[Any] = self.query(
            "SELECT data_json FROM events WHERE run_id = ? AND level = 'progress' ORDER BY id DESC LIMIT 1", [run_id]
        )
        message_rows: List[Any] = self.query(
            "SELECT message FROM events WHERE run_id = ? AND level != 'progress' ORDER BY id DESC LIMIT 1", [run_id]
        )
        progress: Dict[str, Any] = fromJson(progress_rows[0]["data_json"], {}) if progress_rows else {}
        return {
            "done": progress.get("done", 0),
            "total": progress.get("total", 0),
            "message": message_rows[0]["message"] if message_rows else "",
        }

    def failInterruptedRuns(self) -> int:
        """Mark runs left in 'running' by a crash, so history never shows a phantom run."""
        rows: List[Any] = self.query("SELECT id FROM runs WHERE status = 'running'")
        for row in rows:
            self.finishRun(row["id"], "failed", {}, "The run was interrupted before it finished.")
        return len(rows)

    # ---- action journal -------------------------------------------------------

    def recordActions(self, run_id: int, actions: Sequence[Any], first_seq: int = 0) -> List[int]:
        action_ids: List[int] = []
        with self.lock:
            self.connection.execute("BEGIN")
            for offset, action in enumerate(actions):
                cursor: sqlite3.Cursor = self.connection.execute(
                    "INSERT INTO actions (run_id, seq, kind, change_type, things_uuid, google_id, google_list_id, "
                    "title, reason, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        first_seq + offset,
                        action.kind,
                        action.change_type,
                        action.things_uuid,
                        action.google_id,
                        action.google_list_id,
                        action.title,
                        action.reason,
                        toJson(action.payload),
                    ),
                )
                action_ids.append(int(cursor.lastrowid or 0))
            self.connection.execute("COMMIT")
        return action_ids

    def updateAction(self, action_id: int, status: str, error: str = "", google_id: str = "", things_uuid: str = "") -> None:
        self.write(
            "UPDATE actions SET status = ?, error = ?, executed_at = ?, "
            "google_id = CASE WHEN ? != '' THEN ? ELSE google_id END, "
            "things_uuid = CASE WHEN ? != '' THEN ? ELSE things_uuid END WHERE id = ?",
            [status, redactSecrets(error), nowIso(), google_id, google_id, things_uuid, things_uuid, action_id],
        )

    def listActions(self, run_id: int) -> List[Dict[str, Any]]:
        rows: List[Any] = self.query("SELECT * FROM actions WHERE run_id = ? ORDER BY seq, id", [run_id])
        return [decodeRow(row, {"payload_json": "payload"}) for row in rows]

    def taskTimeline(self, things_uuid: str = "", google_id: str = "", limit: int = 200) -> List[Dict[str, Any]]:
        """Return executed actions for one task, newest first."""
        clauses: List[str] = []
        parameters: List[Any] = []
        if things_uuid:
            clauses.append("a.things_uuid = ?")
            parameters.append(things_uuid)
        if google_id:
            clauses.append("a.google_id = ?")
            parameters.append(google_id)
        if not clauses:
            return []
        sql: str = (
            "SELECT a.*, r.mode AS run_mode, r.started_at AS run_started_at FROM actions a JOIN runs r ON r.id = a.run_id "
            "WHERE (" + " OR ".join(clauses) + ") AND a.status != 'planned' ORDER BY a.id DESC LIMIT ?"
        )
        rows: List[Any] = self.query(sql, parameters + [limit])
        return [decodeRow(row, {"payload_json": "payload"}) for row in rows]

    # ---- review queue ---------------------------------------------------------

    def addReviewItem(self, action: Any, run_id: int) -> bool:
        """Insert a review item unless the same situation was already recorded."""
        fingerprint: str = action.payload.get("fingerprint", "")
        if self.query("SELECT id FROM review_items WHERE fingerprint = ?", [fingerprint]):
            return False
        self.write(
            "INSERT INTO review_items (fingerprint, kind, things_uuid, google_id, google_list_id, title, detail_json, "
            "run_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                fingerprint,
                action.payload.get("review_kind", ""),
                action.things_uuid,
                action.google_id,
                action.google_list_id,
                action.title,
                toJson(action.payload.get("detail", {})),
                run_id,
                nowIso(),
            ],
        )
        return True

    def listReviewItems(self, status: Optional[str] = "open", limit: int = 1000) -> List[Dict[str, Any]]:
        if status is None:
            rows: List[Any] = self.query("SELECT * FROM review_items ORDER BY id DESC LIMIT ?", [limit])
        else:
            rows = self.query("SELECT * FROM review_items WHERE status = ? ORDER BY id DESC LIMIT ?", [status, limit])
        return [decodeRow(row, {"detail_json": "detail"}) for row in rows]

    def getReviewItem(self, item_id: int) -> Optional[Dict[str, Any]]:
        rows: List[Any] = self.query("SELECT * FROM review_items WHERE id = ?", [item_id])
        return decodeRow(rows[0], {"detail_json": "detail"}) if rows else None

    def resolveReviewItem(self, item_id: int, resolution: str) -> None:
        self.write(
            "UPDATE review_items SET status = 'resolved', resolution = ?, resolved_at = ? WHERE id = ?",
            [resolution, nowIso(), item_id],
        )

    def supersedeOpenReviews(self, things_uuid: str, google_id: str, keep_fingerprint: str) -> None:
        """Close open items about the same task once the situation has changed."""
        if things_uuid:
            self.write(
                "UPDATE review_items SET status = 'resolved', resolution = 'superseded', resolved_at = ? "
                "WHERE status = 'open' AND things_uuid = ? AND fingerprint != ?",
                [nowIso(), things_uuid, keep_fingerprint],
            )
        elif google_id:
            self.write(
                "UPDATE review_items SET status = 'resolved', resolution = 'superseded', resolved_at = ? "
                "WHERE status = 'open' AND google_id = ? AND things_uuid = '' AND fingerprint != ?",
                [nowIso(), google_id, keep_fingerprint],
            )

    def reviewFingerprints(self) -> Dict[str, str]:
        """Return ``{fingerprint: status}`` for every recorded review item."""
        return {row["fingerprint"]: row["status"] for row in self.query("SELECT fingerprint, status FROM review_items")}

    def countOpenReviews(self) -> int:
        return int(self.query("SELECT COUNT(*) AS n FROM review_items WHERE status = 'open'")[0]["n"])

    # ---- events (logs and live progress) --------------------------------------

    def addEvent(self, level: str, message: str, run_id: int = 0, data: Optional[Dict[str, Any]] = None) -> int:
        event_id: int = self.write(
            "INSERT INTO events (at, run_id, level, message, data_json) VALUES (?, ?, ?, ?, ?)",
            [nowIso(), run_id, level, redactSecrets(message), redactSecrets(toJson(data or {}))],
        )
        if event_id % 500 == 0:
            self.write("DELETE FROM events WHERE id <= ?", [event_id - MAX_EVENTS])
        return event_id

    def listEvents(
        self,
        after_id: int = 0,
        limit: int = 500,
        level: str = "",
        search: str = "",
        run_id: int = 0,
        newest_first: bool = False,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = ["id > ?"]
        parameters: List[Any] = [after_id]
        if level:
            clauses.append("level = ?")
            parameters.append(level)
        if search:
            clauses.append("message LIKE ?")
            parameters.append("%" + search + "%")
        if run_id:
            clauses.append("run_id = ?")
            parameters.append(run_id)
        order: str = "DESC" if newest_first else "ASC"
        sql: str = "SELECT * FROM events WHERE " + " AND ".join(clauses) + " ORDER BY id " + order + " LIMIT ?"
        rows: List[Any] = self.query(sql, parameters + [limit])
        return [decodeRow(row, {"data_json": "data"}) for row in rows]

    def lastEventId(self) -> int:
        return int(self.query("SELECT COALESCE(MAX(id), 0) AS n FROM events")[0]["n"])

    # ---- backup, restore, reset -----------------------------------------------

    def backupsDir(self) -> Path:
        return ensurePrivateDir(self.database_path.parent / "backups")

    def backup(self, retention: int = 20, label: str = "auto") -> Path:
        """Write a consistent copy of the state and prune old automatic copies."""
        stamp: str = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target_path: Path = self.backupsDir() / ("state-" + stamp + "-" + label + ".sqlite")
        with self.lock:
            target: sqlite3.Connection = sqlite3.connect(str(target_path))
            try:
                self.connection.backup(target)
            finally:
                target.close()
        target_path.chmod(0o600)
        self.pruneBackups(retention)
        return target_path

    def pruneBackups(self, retention: int) -> None:
        automatic: List[Path] = sorted(self.backupsDir().glob("state-*-auto.sqlite"))
        for old_path in automatic[: max(0, len(automatic) - retention)]:
            old_path.unlink()

    def listBackups(self) -> List[Dict[str, Any]]:
        backups: List[Dict[str, Any]] = []
        for path in sorted(self.backupsDir().glob("state-*.sqlite"), reverse=True):
            backups.append({"name": path.name, "size": path.stat().st_size, "modified": path.stat().st_mtime})
        return backups

    def restore(self, backup_name: str) -> None:
        """Replace links, review items and sync markers with those of a backup."""
        source_path: Path = self.backupsDir() / Path(backup_name).name
        if not source_path.exists():
            raise SyncError("not_found", "No backup named " + backup_name + ".")
        self.backup(label="before-restore")
        with self.lock:
            self.connection.execute("ATTACH DATABASE ? AS old", (str(source_path),))
            try:
                self.connection.execute("BEGIN")
                for table in SYNC_TABLES:
                    self.connection.execute("DELETE FROM " + table)
                    self.connection.execute("INSERT INTO " + table + " SELECT * FROM old." + table)
                for key in SYNC_META_KEYS:
                    self.connection.execute("DELETE FROM meta WHERE key = ?", (key,))
                    self.connection.execute("INSERT INTO meta SELECT key, value FROM old.meta WHERE key = ?", (key,))
                self.connection.execute("COMMIT")
            except sqlite3.Error as error:
                self.connection.execute("ROLLBACK")
                raise SyncError("blocked", "The backup could not be restored: " + str(error))
            finally:
                self.connection.execute("DETACH DATABASE old")

    def resetSyncState(self) -> Path:
        """Forget links, review items and baselines (after a backup). History and logs stay."""
        backup_path: Path = self.backup(label="before-reset")
        with self.lock:
            self.connection.execute("BEGIN")
            for table in SYNC_TABLES:
                self.connection.execute("DELETE FROM " + table)
            for key in SYNC_META_KEYS:
                self.connection.execute("DELETE FROM meta WHERE key = ?", (key,))
            self.connection.execute("COMMIT")
        return backup_path
