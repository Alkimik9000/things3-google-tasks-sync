"""Plans Google subtasks for Things checklist items. One-way: Things decides, every run."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from things_sync.engine.field_mapper import composeItemTitle, extractItemUuid
from things_sync.engine.plan_context import PlanContext
from things_sync.engine.sync_action import (
    GOOGLE_CHECKLIST,
    GOOGLE_COMPLETE,
    GOOGLE_CREATE,
    GOOGLE_REMOVE,
    GOOGLE_UPDATE,
    LINK_ADOPT,
    THINGS_COMPLETE,
    SyncAction,
)
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import SyncLink
from things_sync.things.things_task import ThingsTask

SUBTASK_MODE: str = "subtasks"
ENDING_KINDS: List[str] = [GOOGLE_REMOVE, GOOGLE_COMPLETE, THINGS_COMPLETE]
OPERATION_WORDS: Dict[str, str] = {"create": "add", "update": "update", "remove": "remove"}


def describeOperations(operations: Dict[str, Any]) -> str:
    """Say what a checklist action does, for the preview: 'Checklist: add 3, remove 1'."""
    parts: List[str] = [
        word + " " + str(len(operations[name])) for name, word in OPERATION_WORDS.items() if operations[name]
    ]
    return "Checklist: " + ", ".join(parts)


class ChecklistPlanner:
    """Runs after the other planners, so it knows which tasks are being created, moved or ended.

    Subtasks are recognised by a marker in their notes, not by stored state, so a
    reset or restored state never duplicates them. Subtasks made by hand on the
    phone carry no marker and are left alone.
    """

    def __init__(self, context: PlanContext) -> None:
        self.context: PlanContext = context
        self.planned: Dict[str, List[SyncAction]] = {}

    def plan(self) -> None:
        context: PlanContext = self.context
        if context.policy("out_update") != "auto":
            return
        for action in context.plan.actions:
            self.planned.setdefault(action.things_uuid, []).append(action)
        for things_uuid in sorted(context.in_scope):
            self.planFor(context.in_scope[things_uuid])
        self.planStrays()

    # ---- one to-do ------------------------------------------------------------

    def plannedKinds(self, things_uuid: str) -> List[str]:
        return [action.kind for action in self.planned.get(things_uuid, [])]

    def isReopening(self, things_uuid: str) -> bool:
        return any(
            action.kind == GOOGLE_UPDATE and action.payload.get("reopen") for action in self.planned.get(things_uuid, [])
        )

    def mirrorOf(self, things_uuid: str) -> Optional[GoogleTask]:
        """The Google task this to-do is, or is about to be, linked to."""
        context: PlanContext = self.context
        for action in self.planned.get(things_uuid, []):
            if action.kind == LINK_ADOPT:
                return context.liveGoogleTask(action.google_id)
        link: Optional[SyncLink] = context.active_links.get(things_uuid)
        return context.liveGoogleTask(link.google_id) if link is not None else None

    def desiredItems(self, task: ThingsTask) -> List[Dict[str, Any]]:
        """The checklist as subtasks should show it; blank rows are skipped."""
        if self.context.config.checklist_mode != SUBTASK_MODE:
            return []
        items: List[Dict[str, Any]] = []
        for item in task.checklist:
            title: str = composeItemTitle(str(item.get("title", "")))
            if title and item.get("uuid"):
                items.append({"item_uuid": str(item["uuid"]), "title": title, "done": bool(item.get("done"))})
        return items

    def planFor(self, task: ThingsTask) -> None:
        context: PlanContext = self.context
        kinds: List[str] = self.plannedKinds(task.uuid)
        if any(kind in ENDING_KINDS for kind in kinds):
            return
        mirror: Optional[GoogleTask] = self.mirrorOf(task.uuid)
        creating: bool = GOOGLE_CREATE in kinds
        usable: bool = mirror is not None and (mirror.isOpen() or self.isReopening(task.uuid))
        if not creating and not usable:
            return
        desired: List[Dict[str, Any]] = self.desiredItems(task)
        if mirror is not None and mirror.parent and not creating:
            # Google allows one level of nesting; a mirror that is itself a subtask cannot have subtasks.
            context.count("checklist_nested_skipped", 1 if desired else 0)
            return
        children: List[GoogleTask] = [] if creating or mirror is None else context.item_children.get(mirror.id, [])
        operations: Dict[str, Any] = self.diff(desired, children)
        if not any(operations[name] for name in OPERATION_WORDS):
            return
        context.add(
            SyncAction(
                kind=GOOGLE_CHECKLIST,
                things_uuid=task.uuid,
                google_id="" if creating or mirror is None else mirror.id,
                google_list_id=context.targetList(task) if creating or mirror is None else mirror.list_id,
                title=task.title,
                reason=describeOperations(operations),
                change_type="out_update",
                payload=operations,
            )
        )

    # ---- comparing ------------------------------------------------------------

    def groupByItem(self, children: List[GoogleTask]) -> Dict[str, List[GoogleTask]]:
        groups: Dict[str, List[GoogleTask]] = {}
        for child in sorted(children, key=lambda entry: (entry.position, entry.id)):
            groups.setdefault(str(extractItemUuid(child.notes)), []).append(child)
        return groups

    def changesFor(self, item: Dict[str, Any], child: GoogleTask) -> Dict[str, Any]:
        changes: Dict[str, Any] = {}
        if child.title != item["title"]:
            changes["title"] = item["title"]
        if child.isOpen() == item["done"]:
            changes["done"] = item["done"]
        return changes

    def diff(self, desired: List[Dict[str, Any]], children: List[GoogleTask]) -> Dict[str, Any]:
        """Return what to create, update and remove so the subtasks equal the checklist."""
        groups: Dict[str, List[GoogleTask]] = self.groupByItem(children)
        operations: Dict[str, Any] = {"create": [], "update": [], "remove": [], "existing": {}}
        after: Optional[str] = None
        for item in desired:
            matches: List[GoogleTask] = groups.pop(item["item_uuid"], [])
            operations["remove"].extend(extra.id for extra in matches[1:])
            if not matches:
                operations["create"].append(dict(item, after=after))
            else:
                operations["existing"][item["item_uuid"]] = matches[0].id
                changes: Dict[str, Any] = self.changesFor(item, matches[0])
                if changes:
                    operations["update"].append(dict(changes, google_id=matches[0].id, item_uuid=item["item_uuid"]))
            if not item["done"]:
                after = item["item_uuid"]
        for leftovers in groups.values():
            operations["remove"].extend(child.id for child in leftovers)
        operations["remove"] = sorted(operations["remove"])
        return operations

    # ---- subtasks that lost their task ----------------------------------------

    def planStrays(self) -> None:
        """A generated subtask dragged out of its task on the phone is removed; the checklist is rebuilt."""
        by_list: Dict[str, List[str]] = {}
        for stray in self.context.stray_items:
            by_list.setdefault(stray.list_id, []).append(stray.id)
        for list_id in sorted(by_list):
            operations: Dict[str, Any] = {"create": [], "update": [], "remove": sorted(by_list[list_id]), "existing": {}}
            self.context.add(
                SyncAction(
                    kind=GOOGLE_CHECKLIST,
                    google_list_id=list_id,
                    title="Checklist subtasks outside their task",
                    reason="No longer under the task they belong to: " + describeOperations(operations).lower(),
                    change_type="out_update",
                    payload=operations,
                )
            )
