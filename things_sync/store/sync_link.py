"""The remembered pairing of one Things to-do with one Google task."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict

STATE_ACTIVE: str = "active"
STATE_CLOSED: str = "closed"
STATE_EXCLUDED: str = "excluded"


@dataclass
class SyncLink:
    """``sent`` is what was last written to Google; ``echo`` is what Google answered.

    Outbound changes compare the mapper's output with ``sent``; inbound changes
    compare Google's current task with ``echo``. Keeping the two apart means
    Google's own normalisation can never look like an edit.
    """

    things_uuid: str
    google_id: str
    google_list_id: str
    sent: Dict[str, Any] = field(default_factory=dict)
    echo: Dict[str, Any] = field(default_factory=dict)
    date_source: str = ""
    state: str = STATE_ACTIVE
    closed_reason: str = ""
    created_at: str = ""
    updated_at: str = ""

    def isActive(self) -> bool:
        return self.state == STATE_ACTIVE

    def toDict(self) -> Dict[str, Any]:
        return asdict(self)
