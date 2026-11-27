"""Decides whether a run started by the schedule should happen at all right now."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from things_sync.config.sync_config import SyncConfig
from things_sync.utils import isWithinQuietHours

MAX_LOG_BYTES: int = 512 * 1024
KEPT_LOG_BYTES: int = 128 * 1024


def scheduleSkipReason(config: SyncConfig, is_locked: bool, current: Optional[datetime] = None) -> str:
    """Return why a scheduled run should be skipped, or an empty string when it should run."""
    if not config.schedule_enabled:
        return "the schedule is switched off"
    if not config.boundListIds():
        return "no Things list is bound to a Google list yet"
    if isWithinQuietHours(config.quiet_start, config.quiet_end, current):
        return "quiet hours (" + config.quiet_start + " to " + config.quiet_end + ")"
    if is_locked:
        return "another sync is already running"
    return ""


def trimLogFile(log_path: Path, max_bytes: int = MAX_LOG_BYTES, kept_bytes: int = KEPT_LOG_BYTES) -> bool:
    """Keep the schedule's own output file small; returns True when it was trimmed."""
    if not log_path.exists() or log_path.stat().st_size <= max_bytes:
        return False
    with open(log_path, "rb") as log_file:
        log_file.seek(-kept_bytes, 2)
        tail: bytes = log_file.read()
    first_line_end: int = tail.find(b"\n")
    with open(log_path, "wb") as log_file:
        log_file.write(tail[first_line_end + 1:])
    return True
