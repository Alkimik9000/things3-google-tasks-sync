"""Safety checks that stop a run until the user confirms it."""

from __future__ import annotations

from typing import Dict, List, Optional

from things_sync.engine.plan_context import PlanContext
from things_sync.engine.sync_action import GOOGLE_REMOVE, THINGS_COMPLETE, SyncAction

MIN_COUNT_FOR_PERCENT: int = 5
MIN_PREVIOUS_FOR_DROP: int = 10


def countRemovals(actions: List[SyncAction]) -> int:
    """Removals that are not ordinary completions."""
    return sum(1 for action in actions if action.kind == GOOGLE_REMOVE and action.payload.get("why") != "completed")


def massRemovalBlock(context: PlanContext) -> Optional[Dict[str, str]]:
    removals: int = countRemovals(context.plan.actions)
    linked: int = len(context.active_links)
    percent: int = int(removals * 100 / linked) if linked else 0
    over_count: bool = removals > context.config.max_removals
    over_percent: bool = removals >= MIN_COUNT_FOR_PERCENT and percent > context.config.max_removal_percent
    if not (over_count or over_percent):
        return None
    return {
        "code": "mass_removal",
        "message": (
            "This run would remove " + str(removals) + " of " + str(linked) + " mirrored Google tasks ("
            + str(percent) + "%). Limits: " + str(context.config.max_removals) + " tasks or "
            + str(context.config.max_removal_percent) + "%."
        ),
    }


def massCompletionBlock(context: PlanContext) -> Optional[Dict[str, str]]:
    completions: int = sum(1 for action in context.plan.actions if action.kind == THINGS_COMPLETE)
    if completions <= context.config.max_removals:
        return None
    return {
        "code": "mass_completion",
        "message": (
            "This run would complete " + str(completions) + " to-dos in Things because they are checked off on Google. "
            "Limit: " + str(context.config.max_removals) + "."
        ),
    }


def readDropBlock(context: PlanContext) -> Optional[Dict[str, str]]:
    previous: Optional[int] = context.previous_in_scope
    current: int = len(context.in_scope)
    if previous is None or previous < MIN_PREVIOUS_FOR_DROP:
        return None
    if current * 100 >= previous * context.config.min_read_percent:
        return None
    return {
        "code": "things_read_drop",
        "message": (
            "Things returned " + str(current) + " to-dos in scope; the last run had " + str(previous)
            + ". This looks like an incomplete read or a large settings change."
        ),
    }


def findBlocks(context: PlanContext) -> List[Dict[str, str]]:
    """Return every safety block that applies to the plan."""
    candidates: List[Optional[Dict[str, str]]] = [
        readDropBlock(context),
        massRemovalBlock(context),
        massCompletionBlock(context),
    ]
    return [block for block in candidates if block is not None]
