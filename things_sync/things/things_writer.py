"""The only code that changes Things. Every write addresses one to-do by its id.

It can complete or reopen a to-do, create one in the Inbox, and change a title,
notes, deadline or When date. It never cancels and never trashes a real to-do.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote

from things_sync.sync_error import SyncError
from things_sync.utils import redactSecrets, runProcess

PROBE_PREFIX: str = "[sync write probe]"
FIELD_SEPARATOR: str = chr(31)
DATE_HANDLER: str = """
on makeDate(isoText)
	set theDate to current date
	set day of theDate to 1
	set year of theDate to ((text 1 thru 4 of isoText) as integer)
	set month of theDate to ((text 6 thru 7 of isoText) as integer)
	set day of theDate to ((text 9 thru 10 of isoText) as integer)
	set time of theDate to 0
	return theDate
end makeDate
"""
SCRIPTS: Dict[str, str] = {
    "complete": """
on run argv
	tell application "Things3"
		set status of to do id (item 1 of argv) to completed
		return (status of to do id (item 1 of argv)) as string
	end tell
end run
""",
    "reopen": """
on run argv
	tell application "Things3"
		set status of to do id (item 1 of argv) to open
		return (status of to do id (item 1 of argv)) as string
	end tell
end run
""",
    "create": """
on run argv
	tell application "Things3"
		set newToDo to make new to do with properties {name:(item 1 of argv), notes:(item 2 of argv)} at beginning of list "Inbox"
		return id of newToDo
	end tell
end run
""",
    "title": """
on run argv
	tell application "Things3"
		set name of to do id (item 1 of argv) to (item 2 of argv)
		return name of to do id (item 1 of argv)
	end tell
end run
""",
    "notes": """
on run argv
	tell application "Things3"
		set notes of to do id (item 1 of argv) to (item 2 of argv)
		return "ok"
	end tell
end run
""",
    "deadline": DATE_HANDLER + """
on run argv
	set theDate to my makeDate(item 2 of argv)
	tell application "Things3"
		set due date of to do id (item 1 of argv) to theDate
		return "ok"
	end tell
end run
""",
    "when": DATE_HANDLER + """
on run argv
	set theDate to my makeDate(item 2 of argv)
	tell application "Things3"
		schedule to do id (item 1 of argv) for theDate
		return "ok"
	end tell
end run
""",
    "read": """
on pad(n)
	if n < 10 then return "0" & (n as string)
	return n as string
end pad

on fmt(d)
	if d is missing value then return ""
	return ((year of d) as string) & "-" & my pad(month of d as integer) & "-" & my pad(day of d)
end fmt

on run argv
	set sep to character id 31
	tell application "Things3"
		set t to to do id (item 1 of argv)
		set dueText to my fmt(due date of t)
		set whenText to my fmt(activation date of t)
		return ((status of t) as string) & sep & dueText & sep & whenText & sep & (name of t) & sep & (notes of t)
	end tell
end run
""",
    "trash": """
on run argv
	tell application "Things3"
		delete to do id (item 1 of argv)
		return "ok"
	end tell
end run
""",
}


def runOsaScriptWithArguments(script: str, arguments: List[str]) -> Tuple[int, str, str]:
    """Text travels as arguments, never inside the script, so no quoting can break out."""
    return runProcess(["osascript", "-"] + arguments, input_text=script, timeout_seconds=60)


class ThingsWriter:
    """AppleScript writes by id, plus the URL scheme for the one thing AppleScript cannot do."""

    def __init__(
        self,
        snapshot_reader: Optional[Any] = None,
        script_runner: Callable[[str, List[str]], Tuple[int, str, str]] = runOsaScriptWithArguments,
        url_opener: Optional[Callable[[str], Tuple[int, str, str]]] = None,
    ) -> None:
        self.snapshot_reader: Optional[Any] = snapshot_reader
        self.script_runner: Callable[[str, List[str]], Tuple[int, str, str]] = script_runner
        self.url_opener: Callable[[str], Tuple[int, str, str]] = url_opener or self.openUrl

    def openUrl(self, url: str) -> Tuple[int, str, str]:
        return runProcess(["open", "-g", url], timeout_seconds=30)

    def runScript(self, name: str, arguments: List[str], what: str) -> str:
        exit_code, output, error_text = self.script_runner(SCRIPTS[name], arguments)
        if exit_code != 0:
            detail: str = redactSecrets(error_text.strip()) or ("osascript exited with " + str(exit_code))
            raise SyncError("things_write_failed", "Things could not " + what + ": " + detail)
        return output.rstrip("\n")

    # ---- writes used by the sync ----------------------------------------------

    def completeToDo(self, things_uuid: str) -> None:
        result: str = self.runScript("complete", [things_uuid], "complete the to-do")
        if result.strip() != "completed":
            raise SyncError("things_write_failed", "Things did not mark the to-do completed (status: " + result + ").")

    def reopenToDo(self, things_uuid: str) -> None:
        result: str = self.runScript("reopen", [things_uuid], "reopen the to-do")
        if result.strip() != "open":
            raise SyncError("things_write_failed", "Things did not reopen the to-do (status: " + result + ").")

    def createInboxToDo(
        self, title: str, notes: str = "", deadline: Optional[str] = None, when_date: Optional[str] = None
    ) -> str:
        """Create a to-do in the Inbox and return its id."""
        things_uuid: str = self.runScript("create", [title, notes], "create the to-do").strip()
        if not things_uuid:
            raise SyncError("things_write_failed", "Things did not return an id for the new to-do.")
        if deadline:
            self.setDeadline(things_uuid, deadline)
        if when_date:
            self.setWhen(things_uuid, when_date)
        return things_uuid

    def setTitle(self, things_uuid: str, title: str) -> None:
        self.runScript("title", [things_uuid, title], "rename the to-do")

    def setNotes(self, things_uuid: str, notes: str) -> None:
        self.runScript("notes", [things_uuid, notes], "change the notes")

    def setDeadline(self, things_uuid: str, iso_date: str) -> None:
        self.runScript("deadline", [things_uuid, iso_date], "set the deadline")

    def setWhen(self, things_uuid: str, iso_date: str) -> None:
        self.runScript("when", [things_uuid, iso_date], "set the When date")

    def clearDeadline(self, things_uuid: str) -> None:
        """AppleScript cannot remove a deadline, so this one write uses the URL scheme."""
        token: Optional[str] = self.snapshot_reader.readAuthToken() if self.snapshot_reader is not None else None
        if not token:
            raise SyncError(
                "things_write_failed", "Removing a deadline needs Things URLs enabled (Things > Settings > General)."
            )
        url: str = "things:///update?auth-token=" + quote(token, safe="") + "&id=" + quote(things_uuid, safe="") + "&deadline="
        exit_code, _, error_text = self.url_opener(url)
        if exit_code != 0:
            raise SyncError("things_write_failed", "Things could not remove the deadline: " + redactSecrets(error_text))

    def updateToDo(self, things_uuid: str, fields: Dict[str, Any]) -> None:
        """Apply accepted Google edits: ``title``, ``notes`` and/or ``due`` (``{target, date}``)."""
        if "title" in fields:
            self.setTitle(things_uuid, str(fields["title"]))
        if "notes" in fields:
            self.setNotes(things_uuid, str(fields["notes"]))
        if "due" in fields:
            self.applyDate(things_uuid, dict(fields["due"]))

    def applyDate(self, things_uuid: str, change: Dict[str, Any]) -> None:
        target: str = str(change.get("target", ""))
        iso_date: Optional[str] = change.get("date")
        if target == "deadline" and iso_date:
            self.setDeadline(things_uuid, iso_date)
        elif target == "deadline":
            self.clearDeadline(things_uuid)
        elif target == "when" and iso_date:
            self.setWhen(things_uuid, iso_date)
        else:
            raise SyncError("things_write_failed", "This date change cannot be applied to Things automatically.")

    # ---- reading back and the write probe -------------------------------------

    def readToDo(self, things_uuid: str) -> Dict[str, str]:
        """Return status, deadline, When date, title and notes as the app reports them."""
        parts: List[str] = self.runScript("read", [things_uuid], "read the to-do").split(FIELD_SEPARATOR)
        padded: List[str] = parts + ["", "", "", "", ""]
        return {
            "status": padded[0],
            "deadline": padded[1],
            "when": padded[2],
            "title": padded[3],
            "notes": FIELD_SEPARATOR.join(padded[4:]).rstrip(FIELD_SEPARATOR),
        }

    def trashProbeToDo(self, things_uuid: str) -> None:
        """Move a probe to-do to the Trash. Refuses anything that is not a probe item."""
        current: Dict[str, str] = self.readToDo(things_uuid)
        if not current["title"].startswith(PROBE_PREFIX):
            raise SyncError("blocked", "Refusing to trash a to-do that is not a write-probe item.")
        self.runScript("trash", [things_uuid], "remove the probe to-do")
