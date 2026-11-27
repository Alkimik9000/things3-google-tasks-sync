"""A few real to-dos rendered the way Google would show them, for the settings preview."""

from __future__ import annotations

from typing import Any, Dict, List

from things_sync.config.sync_config import BUCKET_LABELS, SyncConfig
from things_sync.engine.field_mapper import composeContent, wasShortened
from things_sync.engine.scope_filter import exclusionReason
from things_sync.things.things_date_codec import isSentinelDate
from things_sync.things.things_task import ThingsTask

SAMPLE_LIMIT: int = 4
TRAIT_ORDER: List[str] = ["both_dates", "checklist", "project", "notes", "tags", "when_only", "plain"]


def traitsOf(task: ThingsTask) -> List[str]:
    """Name what a to-do can show about the mapping: dates, checklist, project, notes, tags."""
    has_when: bool = bool(task.when_date) and not isSentinelDate(task.when_date)
    has_deadline: bool = bool(task.deadline) and not isSentinelDate(task.deadline)
    traits: List[str] = []
    if has_when and has_deadline:
        traits.append("both_dates")
    if task.checklist:
        traits.append("checklist")
    if task.project_title:
        traits.append("project")
    if task.notes.strip():
        traits.append("notes")
    if task.tags:
        traits.append("tags")
    if has_when and not has_deadline:
        traits.append("when_only")
    return traits or ["plain"]


def pickSampleTasks(tasks: List[ThingsTask], limit: int = SAMPLE_LIMIT) -> List[ThingsTask]:
    """Choose to-dos that each show something different, in a stable order."""
    ordered: List[ThingsTask] = sorted(tasks, key=lambda task: (-len(traitsOf(task)), task.uuid))
    chosen: List[ThingsTask] = []
    for trait in TRAIT_ORDER:
        candidates: List[ThingsTask] = [task for task in ordered if trait in traitsOf(task) and task not in chosen]
        if candidates and len(chosen) < limit:
            chosen.append(candidates[0])
    return chosen


def renderSample(task: ThingsTask, config: SyncConfig) -> Dict[str, Any]:
    mapped: Dict[str, Any] = composeContent(task, config)
    return {
        "things_uuid": task.uuid,
        "list": BUCKET_LABELS.get(task.bucket, task.bucket),
        "title": mapped["title"],
        "notes": mapped["notes"],
        "due": mapped["due"],
        "date_source": mapped["date_source"],
        "shortened": wasShortened(task, mapped),
    }


def buildSamples(tasks: List[ThingsTask], config: SyncConfig, limit: int = SAMPLE_LIMIT) -> List[Dict[str, Any]]:
    """Render up to ``limit`` mirrored to-dos with the given (possibly unsaved) settings."""
    in_scope: List[ThingsTask] = [task for task in tasks if not exclusionReason(task, config)]
    return [renderSample(task, config) for task in pickSampleTasks(in_scope, limit)]
