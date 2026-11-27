"""What every request handler needs, attached to the Flask app."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from flask import current_app

from things_sync.scheduler.launch_agent import LaunchAgent
from things_sync.server.run_manager import RunManager
from things_sync.server.session_guard import SessionGuard
from things_sync.utils import openInFinder

CONTEXT_KEY: str = "THINGS_SYNC_CONTEXT"
SCHEDULE_CACHE_SECONDS: float = 10.0


class ServerContext:
    """Services, the background run manager, the session guard and the schedule agent."""

    def __init__(
        self,
        services: Any,
        guard: Optional[SessionGuard] = None,
        launch_agent: Optional[LaunchAgent] = None,
        run_manager: Optional[RunManager] = None,
        folder_opener: Optional[Callable[[Path], bool]] = None,
    ) -> None:
        self.services: Any = services
        self.folder_opener: Callable[[Path], bool] = folder_opener or openInFinder
        self.guard: SessionGuard = guard or SessionGuard()
        self.launch_agent: LaunchAgent = launch_agent or LaunchAgent()
        self.run_manager: RunManager = run_manager or RunManager(services)
        self.schedule_cache: Optional[Dict[str, Any]] = None
        self.schedule_cached_at: float = 0.0

    def scheduleStatus(self, fresh: bool = False) -> Dict[str, Any]:
        """Asking launchd spawns a process, so the answer is cached briefly."""
        expired: bool = time.time() - self.schedule_cached_at > SCHEDULE_CACHE_SECONDS
        if fresh or expired or self.schedule_cache is None:
            self.schedule_cache = self.launch_agent.status()
            self.schedule_cached_at = time.time()
        return self.schedule_cache


def currentContext() -> ServerContext:
    """Return the context of the app handling the current request."""
    return current_app.config[CONTEXT_KEY]
