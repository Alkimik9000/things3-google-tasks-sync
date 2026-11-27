"""The result of planning: actions, statistics, warnings and safety blocks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

from things_sync.engine.sync_action import SyncAction
from things_sync.utils import hashJson


@dataclass
class SyncPlan:
    """What a run would do. ``blocks`` lists safety checks that need confirmation."""

    actions: List[SyncAction] = field(default_factory=list)
    stats: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    blocks: List[Dict[str, str]] = field(default_factory=list)
    review_fingerprints: List[str] = field(default_factory=list)

    def fingerprint(self) -> str:
        """Stable hash of the actions, used to make sure an approved plan is still current."""
        signatures: List[str] = sorted(hashJson(action.signature()) for action in self.actions)
        return hashJson(signatures)

    def countByKind(self) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        for action in self.actions:
            counts[action.kind] = counts.get(action.kind, 0) + 1
        return counts

    def hasKind(self, kinds: List[str]) -> bool:
        return any(action.kind in kinds for action in self.actions)
