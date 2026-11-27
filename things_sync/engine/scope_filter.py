"""Decides which Things to-dos are mirrored."""

from __future__ import annotations

from typing import Dict, List, Optional

from things_sync.config.sync_config import SyncConfig
from things_sync.things.things_task import ThingsTask

REASON_LABELS: Dict[str, str] = {
    "repeating_template": "Repeating templates (never synced)",
    "inactive_project": "Inside a trashed, completed or cancelled project",
    "list_not_synced": "In a Things list that is not bound to a Google list",
    "area_filtered": "Excluded by the area filter",
    "project_filtered": "Excluded by the project filter",
    "tag_filtered": "Excluded by the tag filter",
    "unlinked_by_user": "Sync stopped for this to-do in Review",
}


def passesFilter(mode: str, selected: List[str], values: List[Optional[str]]) -> bool:
    """Apply an all / include / exclude filter to the values a to-do has."""
    present: List[str] = [value for value in values if value]
    if mode == "include":
        return any(value in selected for value in present)
    if mode == "exclude":
        return not any(value in selected for value in present)
    return True


def exclusionReason(task: ThingsTask, config: SyncConfig) -> str:
    """Return why a to-do is out of scope, or an empty string when it is mirrored."""
    if task.is_repeating_template:
        return "repeating_template"
    if task.parent_inactive:
        return "inactive_project"
    if not config.list_bindings.get(task.bucket):
        return "list_not_synced"
    if not passesFilter(config.area_filter_mode, config.area_filter_uuids, [task.area_uuid]):
        return "area_filtered"
    if not passesFilter(config.project_filter_mode, config.project_filter_uuids, [task.project_uuid]):
        return "project_filtered"
    if not passesFilter(config.tag_filter_mode, config.tag_filter_titles, list(task.tags)):
        return "tag_filtered"
    return ""
