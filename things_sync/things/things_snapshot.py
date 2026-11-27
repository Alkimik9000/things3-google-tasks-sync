"""Everything one read of Things produced."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from things_sync.things.things_task import ThingsTask


@dataclass
class ThingsSnapshot:
    """Open to-dos, the status of every to-do, structure lists and read diagnostics."""

    tasks: Dict[str, ThingsTask] = field(default_factory=dict)
    status_by_uuid: Dict[str, str] = field(default_factory=dict)
    areas: List[Dict[str, str]] = field(default_factory=list)
    projects: List[Dict[str, str]] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def statusOf(self, uuid: str) -> str:
        """Return open, completed, canceled, trashed or missing."""
        return self.status_by_uuid.get(uuid, "missing")
