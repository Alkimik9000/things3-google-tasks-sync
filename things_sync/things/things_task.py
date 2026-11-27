"""One open Things to-do, as the sync engine sees it."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ThingsTask:
    """Content and structure of a to-do read from Things."""

    uuid: str
    title: str = ""
    notes: str = ""
    bucket: str = "anytime"
    when_date: Optional[str] = None
    deadline: Optional[str] = None
    reminder_time: Optional[str] = None
    project_uuid: Optional[str] = None
    project_title: str = ""
    area_uuid: Optional[str] = None
    area_title: str = ""
    heading_title: str = ""
    tags: List[str] = field(default_factory=list)
    checklist: List[Dict[str, Any]] = field(default_factory=list)
    is_repeating_template: bool = False
    parent_inactive: bool = False
    modified: float = 0.0

    def toDict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable copy."""
        return asdict(self)
