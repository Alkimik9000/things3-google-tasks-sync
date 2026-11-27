"""What a caller asks the runner to do."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import List, Optional

MODE_DRY_RUN: str = "dry_run"
MODE_APPLY: str = "apply"


@dataclass
class RunRequest:
    """``confirmed_blocks`` lists safety-block codes the user has explicitly accepted."""

    mode: str = MODE_DRY_RUN
    trigger: str = "manual"
    confirmed_blocks: List[str] = field(default_factory=list)
    expected_fingerprint: str = ""
    cancel_event: Optional[threading.Event] = None

    def isCancelled(self) -> bool:
        return self.cancel_event is not None and self.cancel_event.is_set()
