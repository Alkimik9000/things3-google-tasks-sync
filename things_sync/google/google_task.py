"""One Google task, reduced to the fields the syncer uses."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional

STATUS_OPEN: str = "needsAction"
STATUS_COMPLETED: str = "completed"
DUE_SUFFIX: str = "T00:00:00.000Z"


@dataclass
class GoogleTask:
    """A task as returned by the Google Tasks API."""

    id: str
    list_id: str
    title: str = ""
    notes: str = ""
    due: Optional[str] = None
    status: str = STATUS_OPEN
    deleted: bool = False
    hidden: bool = False
    parent: Optional[str] = None
    position: str = ""
    etag: str = ""
    updated: str = ""

    def isOpen(self) -> bool:
        return self.status == STATUS_OPEN and not self.deleted

    def content(self) -> Dict[str, Any]:
        """Return the fields that are compared between runs."""
        return {"title": self.title, "notes": self.notes, "due": self.due}

    def toDict(self) -> Dict[str, Any]:
        return asdict(self)


def googleTaskFromApi(raw: Dict[str, Any], list_id: str) -> GoogleTask:
    """Convert an API resource; ``due`` keeps only its date part (Google ignores the time)."""
    due_raw: Optional[str] = raw.get("due")
    return GoogleTask(
        id=raw.get("id", ""),
        list_id=list_id,
        title=raw.get("title", "") or "",
        notes=raw.get("notes", "") or "",
        due=due_raw[:10] if due_raw else None,
        status=raw.get("status", STATUS_OPEN),
        deleted=bool(raw.get("deleted", False)),
        hidden=bool(raw.get("hidden", False)),
        parent=raw.get("parent"),
        position=raw.get("position", "") or "",
        etag=raw.get("etag", ""),
        updated=raw.get("updated", ""),
    )


def contentToApiBody(content: Dict[str, Any]) -> Dict[str, Any]:
    """Build a request body from ``{title, notes, due}``; a None due clears the date."""
    body: Dict[str, Any] = {}
    if "title" in content:
        body["title"] = content["title"]
    if "notes" in content:
        body["notes"] = content["notes"]
    if "due" in content:
        body["due"] = (content["due"] + DUE_SUFFIX) if content["due"] else None
    return body
