"""Proves every Things write the sync relies on, using one throwaway Inbox to-do.

The probe creates a clearly named to-do, exercises each write on it, reads the
result back from the app after every step, and finally moves that one to-do to
the Trash. It never touches any other to-do.
"""

from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any, Callable, Dict, List, Optional

from things_sync.sync_error import SyncError
from things_sync.things.things_writer import PROBE_PREFIX

PROBE_TITLE: str = PROBE_PREFIX + " \U0001F9F9\U0001F4CD \u05d1\u05d3\u05d9\u05e7\u05ea \u05db\u05ea\u05d9\u05d1\u05d4, safe to delete"
PROBE_RENAMED: str = PROBE_PREFIX + " renamed \"quotes\" & \\ backslash"
PROBE_NOTES: str = "First line\n\u05e9\u05d5\u05e8\u05d4 \u05e9\u05e0\u05d9\u05d9\u05d4 \"quoted\"\nthird: 100% & done"
URL_SETTLE_SECONDS: float = 0.5
URL_SETTLE_ATTEMPTS: int = 20


class WriteProbe:
    """Runs the steps in order and records one result per step."""

    def __init__(self, things_writer: Any, sleeper: Callable[[float], None] = time.sleep) -> None:
        self.things_writer: Any = things_writer
        self.sleeper: Callable[[float], None] = sleeper
        self.results: List[Dict[str, Any]] = []
        self.things_uuid: str = ""

    # ---- entry point ----------------------------------------------------------

    def run(self) -> Dict[str, Any]:
        """Return ``{passed, results, things_uuid}``; the probe to-do is always cleaned up."""
        far_date: str = (date.today() + timedelta(days=400)).isoformat()
        later_date: str = (date.today() + timedelta(days=430)).isoformat()
        try:
            self.runSteps(far_date, later_date)
        finally:
            self.cleanUp()
        passed: bool = all(result["passed"] for result in self.results)
        return {"passed": passed, "results": self.results, "things_uuid": self.things_uuid}

    def runSteps(self, far_date: str, later_date: str) -> None:
        if not self.step("Create a to-do in the Inbox", self.create, {"title": PROBE_TITLE, "status": "open"}):
            return
        self.step("Rename it", self.rename, {"title": PROBE_RENAMED})
        self.step("Change its notes", self.changeNotes, {"notes": PROBE_NOTES})
        self.step("Set a deadline", lambda: self.things_writer.setDeadline(self.things_uuid, far_date), {"deadline": far_date})
        self.step("Remove the deadline", self.removeDeadline, {"deadline": ""})
        self.step("Set a When date", lambda: self.things_writer.setWhen(self.things_uuid, later_date), {"when": later_date})
        self.step("Complete it", lambda: self.things_writer.completeToDo(self.things_uuid), {"status": "completed"})
        self.step("Reopen it", lambda: self.things_writer.reopenToDo(self.things_uuid), {"status": "open"})

    # ---- steps ----------------------------------------------------------------

    def create(self) -> None:
        self.things_uuid = self.things_writer.createInboxToDo(PROBE_TITLE, "")

    def rename(self) -> None:
        self.things_writer.setTitle(self.things_uuid, PROBE_RENAMED)

    def changeNotes(self) -> None:
        self.things_writer.setNotes(self.things_uuid, PROBE_NOTES)

    def removeDeadline(self) -> None:
        """The URL scheme is asynchronous, so wait until the app shows the change."""
        self.things_writer.clearDeadline(self.things_uuid)
        for _ in range(URL_SETTLE_ATTEMPTS):
            if self.things_writer.readToDo(self.things_uuid)["deadline"] == "":
                return
            self.sleeper(URL_SETTLE_SECONDS)

    def step(self, name: str, action: Callable[[], None], expected: Dict[str, str]) -> bool:
        """Run one write, read the to-do back and compare the fields that should have changed."""
        try:
            action()
            actual: Dict[str, str] = self.things_writer.readToDo(self.things_uuid)
        except SyncError as error:
            self.results.append({"step": name, "passed": False, "detail": error.message})
            return False
        wrong: List[str] = [
            field_name + " is '" + actual.get(field_name, "") + "', expected '" + value + "'"
            for field_name, value in expected.items()
            if actual.get(field_name, "") != value
        ]
        self.results.append({"step": name, "passed": not wrong, "detail": "; ".join(wrong)})
        return not wrong

    def cleanUp(self) -> None:
        if not self.things_uuid:
            return
        detail: str = ""
        try:
            self.things_writer.trashProbeToDo(self.things_uuid)
        except SyncError as error:
            detail = error.message
        self.results.append({"step": "Move the probe to-do to the Trash", "passed": detail == "", "detail": detail})


def describeProbe(report: Dict[str, Any]) -> List[str]:
    """Render a probe report as text lines."""
    lines: List[str] = []
    for result in report["results"]:
        mark: str = "ok  " if result["passed"] else "FAIL"
        suffix: Optional[str] = (": " + result["detail"]) if result["detail"] else ""
        lines.append(mark + " " + result["step"] + (suffix or ""))
    lines.append("All Things writes work." if report["passed"] else "Some Things writes do not work; see above.")
    return lines
