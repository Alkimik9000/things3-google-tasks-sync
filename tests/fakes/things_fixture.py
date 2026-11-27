"""A synthetic Things database with the real table and column names and invented rows."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, List, Optional

from things_sync.things.things_date_codec import encodeThingsDate

SCHEMA: str = """
CREATE TABLE TMTask (
    uuid TEXT PRIMARY KEY, leavesTombstone INTEGER, creationDate REAL, userModificationDate REAL,
    type INTEGER, status INTEGER, stopDate REAL, trashed INTEGER, title TEXT, notes TEXT, notesSync INTEGER,
    cachedTags BLOB, start INTEGER, startDate INTEGER, startBucket INTEGER, reminderTime INTEGER,
    lastReminderInteractionDate REAL, deadline INTEGER, deadlineSuppressionDate INTEGER, t2_deadlineOffset INTEGER,
    "index" INTEGER, todayIndex INTEGER, todayIndexReferenceDate INTEGER, area TEXT, project TEXT, heading TEXT,
    contact TEXT, untrashedLeafActionsCount INTEGER, openUntrashedLeafActionsCount INTEGER,
    checklistItemsCount INTEGER, openChecklistItemsCount INTEGER, rt1_repeatingTemplate TEXT,
    rt1_recurrenceRule BLOB, rt1_instanceCreationStartDate INTEGER, rt1_instanceCreationPaused INTEGER,
    rt1_instanceCreationCount INTEGER, rt1_afterCompletionReferenceDate INTEGER, rt1_nextInstanceStartDate INTEGER,
    experimental BLOB, repeater BLOB, repeaterMigrationDate REAL
);
CREATE TABLE TMChecklistItem (
    uuid TEXT PRIMARY KEY, userModificationDate REAL, creationDate REAL, title TEXT, status INTEGER,
    stopDate REAL, "index" INTEGER, task TEXT, leavesTombstone INTEGER, experimental BLOB
);
CREATE TABLE TMArea (uuid TEXT PRIMARY KEY, title TEXT, visible INTEGER, "index" INTEGER, cachedTags BLOB, experimental BLOB);
CREATE TABLE TMTag (uuid TEXT PRIMARY KEY, title TEXT, shortcut TEXT, usedDate REAL, parent TEXT, "index" INTEGER, experimental BLOB);
CREATE TABLE TMTaskTag (tasks TEXT NOT NULL, tags TEXT NOT NULL);
CREATE TABLE TMSettings (
    uuid TEXT PRIMARY KEY, logInterval INTEGER, manualLogDate REAL, groupTodayByParent INTEGER,
    uriSchemeAuthenticationToken TEXT, experimental BLOB
);
"""
START_INBOX: int = 0
START_ANYTIME: int = 1
START_SOMEDAY: int = 2


class ThingsFixture:
    """Builds and edits the synthetic database the way Things itself would."""

    def __init__(self, database_path: Path) -> None:
        self.database_path: Path = database_path
        self.counter: int = 0
        connection: sqlite3.Connection = self.connect()
        connection.executescript(SCHEMA)
        connection.execute(
            "INSERT INTO TMSettings (uuid, uriSchemeAuthenticationToken) VALUES (?, ?)", ("settings", "fixture-token")
        )
        connection.commit()
        connection.close()

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.database_path))

    def execute(self, sql: str, parameters: tuple = ()) -> None:
        connection: sqlite3.Connection = self.connect()
        connection.execute(sql, parameters)
        connection.commit()
        connection.close()

    def nextUuid(self, prefix: str) -> str:
        self.counter += 1
        return prefix + str(self.counter).zfill(6) + "FixtureUuid"

    def addArea(self, title: str) -> str:
        uuid: str = self.nextUuid("Area")
        self.execute("INSERT INTO TMArea (uuid, title, visible) VALUES (?, ?, 1)", (uuid, title))
        return uuid

    def addTag(self, title: str) -> str:
        uuid: str = self.nextUuid("Tag")
        self.execute("INSERT INTO TMTag (uuid, title) VALUES (?, ?)", (uuid, title))
        return uuid

    def tagTask(self, task_uuid: str, tag_uuid: str) -> None:
        self.execute("INSERT INTO TMTaskTag (tasks, tags) VALUES (?, ?)", (task_uuid, tag_uuid))

    def addRow(self, task_type: int, title: str, **columns: Any) -> str:
        uuid: str = columns.pop("uuid", None) or self.nextUuid("Task")
        values: dict = {
            "uuid": uuid,
            "type": task_type,
            "status": 0,
            "trashed": 0,
            "title": title,
            "notes": "",
            "start": START_ANYTIME,
            "userModificationDate": 1.0,
        }
        values.update(columns)
        names: List[str] = list(values.keys())
        sql: str = (
            "INSERT INTO TMTask (" + ", ".join('"' + name + '"' for name in names) + ") VALUES ("
            + ", ".join("?" for _ in names) + ")"
        )
        self.execute(sql, tuple(values[name] for name in names))
        return uuid

    def addToDo(
        self,
        title: str,
        start: int = START_ANYTIME,
        when: Optional[str] = None,
        deadline: Optional[str] = None,
        notes: str = "",
        project: Optional[str] = None,
        area: Optional[str] = None,
        heading: Optional[str] = None,
        **columns: Any
    ) -> str:
        return self.addRow(
            0,
            title,
            start=start,
            startDate=encodeThingsDate(when) if when else None,
            deadline=encodeThingsDate(deadline) if deadline else None,
            notes=notes,
            project=project,
            area=area,
            heading=heading,
            **columns
        )

    def addProject(self, title: str, area: Optional[str] = None, start: int = START_ANYTIME, **columns: Any) -> str:
        return self.addRow(1, title, area=area, start=start, **columns)

    def addHeading(self, title: str, project: str) -> str:
        return self.addRow(2, title, project=project)

    def addRepeatingTemplate(self, title: str) -> str:
        return self.addRow(0, title, start=START_SOMEDAY, startDate=encodeThingsDate("4001-01-01"), rt1_recurrenceRule=b"rule")

    def addChecklistItem(self, task_uuid: str, title: str, done: bool = False, index: int = 0) -> str:
        uuid: str = self.nextUuid("Check")
        self.execute(
            'INSERT INTO TMChecklistItem (uuid, title, status, "index", task) VALUES (?, ?, ?, ?, ?)',
            (uuid, title, 3 if done else 0, index, task_uuid),
        )
        return uuid

    def setColumn(self, task_uuid: str, column: str, value: Any) -> None:
        self.execute('UPDATE TMTask SET "' + column + '" = ? WHERE uuid = ?', (value, task_uuid))

    def complete(self, task_uuid: str) -> None:
        self.setColumn(task_uuid, "status", 3)

    def cancel(self, task_uuid: str) -> None:
        self.setColumn(task_uuid, "status", 2)

    def trash(self, task_uuid: str) -> None:
        self.setColumn(task_uuid, "trashed", 1)

    def remove(self, task_uuid: str) -> None:
        self.execute("DELETE FROM TMTask WHERE uuid = ?", (task_uuid,))

    def setDate(self, task_uuid: str, column: str, iso_date: Optional[str]) -> None:
        self.setColumn(task_uuid, column, encodeThingsDate(iso_date) if iso_date else None)

    def readColumn(self, task_uuid: str, column: str) -> Any:
        connection: sqlite3.Connection = self.connect()
        row: Any = connection.execute('SELECT "' + column + '" FROM TMTask WHERE uuid = ?', (task_uuid,)).fetchone()
        connection.close()
        return row[0] if row else None

    def dump(self) -> List[tuple]:
        """Every task row, for asserting that nothing changed."""
        connection: sqlite3.Connection = self.connect()
        rows: List[tuple] = connection.execute("SELECT * FROM TMTask ORDER BY uuid").fetchall()
        connection.close()
        return rows
