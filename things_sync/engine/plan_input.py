"""Everything the planner needs, gathered before planning starts."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from things_sync.config.sync_config import SyncConfig
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import SyncLink
from things_sync.things.things_snapshot import ThingsSnapshot


@dataclass
class PlanInput:
    """A frozen view of both sides plus remembered state. The planner only reads it."""

    config: SyncConfig
    snapshot: ThingsSnapshot
    google_tasks: Dict[str, List[GoogleTask]] = field(default_factory=dict)
    links: List[SyncLink] = field(default_factory=list)
    review_status: Dict[str, str] = field(default_factory=dict)
    baselined_lists: List[str] = field(default_factory=list)
    previous_in_scope: Optional[int] = None
