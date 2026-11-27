"""One planned change."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List

GOOGLE_CREATE: str = "google_create"
GOOGLE_UPDATE: str = "google_update"
GOOGLE_MOVE: str = "google_move"
GOOGLE_COMPLETE: str = "google_complete"
GOOGLE_REMOVE: str = "google_remove"
GOOGLE_CHECKLIST: str = "google_checklist"
LINK_ADOPT: str = "link_adopt"
LINK_CLOSE: str = "link_close"
THINGS_COMPLETE: str = "things_complete"
THINGS_CAPTURE: str = "things_capture"
THINGS_UPDATE: str = "things_update"
THINGS_REOPEN: str = "things_reopen"
REVIEW: str = "review"

THINGS_WRITE_KINDS: List[str] = [THINGS_COMPLETE, THINGS_CAPTURE, THINGS_UPDATE, THINGS_REOPEN]
KIND_LABELS: Dict[str, str] = {
    GOOGLE_CREATE: "Create in Google",
    GOOGLE_UPDATE: "Update in Google",
    GOOGLE_MOVE: "Move in Google",
    GOOGLE_COMPLETE: "Complete in Google",
    GOOGLE_REMOVE: "Remove from Google",
    GOOGLE_CHECKLIST: "Update subtasks in Google",
    LINK_ADOPT: "Link existing Google task",
    LINK_CLOSE: "Stop tracking",
    THINGS_COMPLETE: "Complete in Things",
    THINGS_CAPTURE: "Add to Things Inbox",
    THINGS_UPDATE: "Update in Things",
    THINGS_REOPEN: "Reopen in Things",
    REVIEW: "Needs your review",
}


@dataclass
class SyncAction:
    """A single step of a plan; ``payload`` carries everything needed to execute it."""

    kind: str
    things_uuid: str = ""
    google_id: str = ""
    google_list_id: str = ""
    title: str = ""
    reason: str = ""
    change_type: str = ""
    payload: Dict[str, Any] = field(default_factory=dict)

    def signature(self) -> List[Any]:
        """Identify the action for the plan fingerprint."""
        return [self.kind, self.things_uuid, self.google_id, self.google_list_id, self.payload]

    def toDict(self) -> Dict[str, Any]:
        return asdict(self)
