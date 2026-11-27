"""List membership and dates read from the Things app in one batched AppleScript."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from things_sync.sync_error import SyncError
from things_sync.utils import formatIsoDate, runProcess

# Order is the precedence when the app shows one to-do in several lists.
APP_LISTS: List[Tuple[str, str]] = [
    ("inbox", "Inbox"),
    ("today", "Today"),
    ("upcoming", "Upcoming"),
    ("anytime", "Anytime"),
    ("someday", "Someday"),
]
MAX_ATTEMPTS: int = 3
SCRIPT_HEADER: str = """
on fmt(d)
	if d is missing value then return ""
	return ((year of d) as string) & "-" & ((month of d as integer) as string) & "-" & ((day of d) as string)
end fmt

on dump(listName)
	tell application "Things3"
		set idList to id of to dos of list listName
		set whenList to activation date of to dos of list listName
		set dueList to due date of to dos of list listName
		set idCheck to id of to dos of list listName
	end tell
	if idList is not equal to idCheck then return "RETRY" & linefeed
	set outText to ""
	repeat with i from 1 to (count of idList)
		set outText to outText & listName & tab & (item i of idList) & tab & (my fmt(item i of whenList)) & tab & (my fmt(item i of dueList)) & linefeed
	end repeat
	return outText
end dump
"""


def runOsaScript(script: str) -> Tuple[int, str, str]:
    """Run an AppleScript given on standard input."""
    return runProcess(["osascript", "-"], input_text=script, timeout_seconds=120)


def padDate(raw_date: str) -> Optional[str]:
    """Turn ``2026-3-7`` into ``2026-03-07``; empty input gives None."""
    parts: List[str] = raw_date.strip().split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    return formatIsoDate(int(parts[0]), int(parts[1]), int(parts[2]))


class ThingsAppReader:
    """Ask Things which list each to-do is in, with its When and deadline dates."""

    def __init__(self, script_runner: Callable[[str], Tuple[int, str, str]] = runOsaScript) -> None:
        self.script_runner: Callable[[str], Tuple[int, str, str]] = script_runner

    def buildScript(self) -> str:
        """Whole lists are fetched in bulk and re-checked so rows cannot be misaligned."""
        calls: List[str] = ['(my dump("' + app_name + '"))' for _, app_name in APP_LISTS]
        return SCRIPT_HEADER + "\nreturn " + " & ".join(calls) + "\n"

    def readLists(self) -> Dict[str, Any]:
        """Return ``{"entries": {uuid: {bucket, when_date, deadline}}, "list_counts": {...}}``."""
        last_error: str = "Things changed while it was being read."
        for _ in range(MAX_ATTEMPTS):
            exit_code, output, error_text = self.script_runner(self.buildScript())
            if exit_code != 0:
                last_error = error_text.strip() or "osascript exited with " + str(exit_code)
                break
            if "RETRY" not in output:
                return self.parseOutput(output)
        raise SyncError("things_unavailable", "Could not read lists from the Things app: " + last_error)

    def parseOutput(self, output: str) -> Dict[str, Any]:
        bucket_by_app_name: Dict[str, str] = {app_name: bucket for bucket, app_name in APP_LISTS}
        precedence: Dict[str, int] = {bucket: index for index, (bucket, _) in enumerate(APP_LISTS)}
        entries: Dict[str, Dict[str, Any]] = {}
        list_counts: Dict[str, int] = {bucket: 0 for bucket, _ in APP_LISTS}
        for line in output.splitlines():
            parts: List[str] = line.split("\t")
            if len(parts) < 4 or parts[0] not in bucket_by_app_name:
                continue
            bucket: str = bucket_by_app_name[parts[0]]
            list_counts[bucket] += 1
            known: Optional[Dict[str, Any]] = entries.get(parts[1])
            if known is not None and precedence[known["bucket"]] <= precedence[bucket]:
                continue
            entries[parts[1]] = {"bucket": bucket, "when_date": padDate(parts[2]), "deadline": padDate(parts[3])}
        return {"entries": entries, "list_counts": list_counts}
