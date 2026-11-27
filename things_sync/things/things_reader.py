"""Combines the database snapshot with what the Things app reports."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from things_sync.sync_error import SyncError
from things_sync.things.things_date_codec import isSentinelDate
from things_sync.things.things_snapshot import ThingsSnapshot
from things_sync.things.things_task import ThingsTask

MAX_SAMPLES: int = 10


class ThingsReader:
    """Content and structure come from the database; lists and dates from the app.

    When the app cannot be scripted, database-derived lists and dates are used
    and a warning is recorded, so a sync never runs on half a read.
    """

    def __init__(self, snapshot_reader: Any, app_reader: Optional[Any] = None) -> None:
        self.snapshot_reader: Any = snapshot_reader
        self.app_reader: Optional[Any] = app_reader

    def read(self) -> ThingsSnapshot:
        """Return the joined snapshot with cross-check diagnostics."""
        snapshot: ThingsSnapshot = self.snapshot_reader.read()
        snapshot.diagnostics["app_overlay"] = False
        if self.app_reader is None:
            return snapshot
        try:
            app_data: Dict[str, Any] = self.app_reader.readLists()
        except SyncError as error:
            snapshot.warnings.append(error.message + " Using database-derived lists and dates.")
            return snapshot
        self.applyOverlay(snapshot, app_data)
        return snapshot

    def applyOverlay(self, snapshot: ThingsSnapshot, app_data: Dict[str, Any]) -> None:
        entries: Dict[str, Dict[str, Any]] = app_data["entries"]
        stats: Dict[str, Any] = {
            "app_overlay": True,
            "app_list_counts": app_data["list_counts"],
            "app_listed": len(entries),
            "app_matched": 0,
            "app_not_open_todos": 0,
            "bucket_mismatches": 0,
            "date_mismatches": 0,
            "mismatch_samples": [],
        }
        for uuid, entry in entries.items():
            task: Optional[ThingsTask] = snapshot.tasks.get(uuid)
            if task is None:
                stats["app_not_open_todos"] += 1
                continue
            stats["app_matched"] += 1
            self.mergeEntry(task, entry, stats)
        stats["db_only"] = len(snapshot.tasks) - stats["app_matched"]
        snapshot.diagnostics.update(stats)
        if stats["date_mismatches"]:
            snapshot.warnings.append(
                str(stats["date_mismatches"]) + " date(s) decoded from the database differ from the app; app values were used."
            )

    def mergeEntry(self, task: ThingsTask, entry: Dict[str, Any], stats: Dict[str, Any]) -> None:
        """Count disagreements, then let the app's values win."""
        samples: List[str] = stats["mismatch_samples"]
        if entry["bucket"] != task.bucket and not task.is_repeating_template:
            stats["bucket_mismatches"] += 1
            self.addSample(samples, task.uuid + " list db=" + task.bucket + " app=" + entry["bucket"])
        if not task.is_repeating_template:
            for field_name in ["when_date", "deadline"]:
                db_value: Optional[str] = getattr(task, field_name)
                app_value: Optional[str] = entry[field_name]
                if isSentinelDate(db_value) or isSentinelDate(app_value) or db_value == app_value:
                    continue
                stats["date_mismatches"] += 1
                self.addSample(samples, task.uuid + " " + field_name + " db=" + str(db_value) + " app=" + str(app_value))
        task.bucket = entry["bucket"]
        task.when_date = entry["when_date"]
        task.deadline = entry["deadline"]

    def addSample(self, samples: List[str], text: str) -> None:
        if len(samples) < MAX_SAMPLES:
            samples.append(text)
