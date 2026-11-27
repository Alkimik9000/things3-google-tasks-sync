"""Turns the control-center status into the few words the menu-bar item shows."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

ICON_IDLE: str = "\u21c4"
ICON_BUSY: str = "\u21c4 \u21bb"
ICON_ATTENTION: str = "\u21c4 !"
SETUP_LINES: Dict[str, str] = {
    "things_missing": "Things 3 was not found",
    "client_file_missing": "Google client file is missing",
    "sign_in": "Sign in to Google",
    "bind_lists": "Choose the Google lists",
    "first_sync": "Ready for the first sync",
}
PROBLEM_STATUSES: Dict[str, str] = {
    "failed": "Last sync failed",
    "partial": "Last sync finished with errors",
    "blocked": "Last sync was stopped by a safety check",
}


def shortTime(iso_text: str) -> str:
    """Show a stored UTC timestamp as local ``26 Nov 21:17``; ``never`` when empty or unreadable."""
    try:
        moment: datetime = datetime.fromisoformat(iso_text)
    except ValueError:
        return "never"
    return moment.astimezone().strftime("%d %b %H:%M")


def statusLine(status: Dict[str, Any]) -> str:
    current: Optional[Dict[str, Any]] = status.get("current_run")
    if current:
        return "Syncing\u2026" if current.get("mode") == "apply" else "Preparing a preview\u2026"
    setup_line: Optional[str] = SETUP_LINES.get(str(status.get("next_step")))
    if setup_line:
        return setup_line
    last_apply: Dict[str, Any] = status.get("last_apply") or {}
    problem: Optional[str] = PROBLEM_STATUSES.get(str(last_apply.get("status")))
    if problem:
        return problem
    return "In sync \u00b7 last sync " + shortTime(str(last_apply.get("finished_at", "")))


def needsAttention(status: Dict[str, Any]) -> bool:
    """Attention means review items, an error, or unfinished setup; a quiet success never does."""
    last_apply: Dict[str, Any] = status.get("last_apply") or {}
    return (
        int(status.get("open_reviews", 0)) > 0
        or str(last_apply.get("status")) in PROBLEM_STATUSES
        or str(status.get("next_step")) != "ready"
    )


def scheduleLine(status: Dict[str, Any]) -> str:
    schedule: Dict[str, Any] = status.get("schedule") or {}
    if not schedule.get("enabled"):
        return "Turn On Schedule"
    return "Pause Schedule (every " + str(schedule.get("interval_minutes")) + " min)"


def describeMenu(status: Dict[str, Any]) -> Dict[str, str]:
    """Return ``{icon, status, review, sync, schedule}`` texts for the menu."""
    reviews: int = int(status.get("open_reviews", 0))
    icon: str = ICON_IDLE
    if status.get("current_run"):
        icon = ICON_BUSY
    elif needsAttention(status):
        icon = ICON_ATTENTION
    return {
        "icon": icon,
        "status": statusLine(status),
        "review": ("Review: " + str(reviews) + " waiting") if reviews else "Review: nothing waiting",
        "sync": "Sync Now (preview first)" if status.get("dry_run_default") else "Sync Now",
        "schedule": scheduleLine(status),
    }
