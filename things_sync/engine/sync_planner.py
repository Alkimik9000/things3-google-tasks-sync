"""The pure planner: compares both sides with remembered state and lists what to do."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from things_sync.engine.checklist_planner import ChecklistPlanner
from things_sync.engine.field_mapper import changedFields, contentOnly, wasShortened
from things_sync.engine.inbound_planner import InboundPlanner
from things_sync.engine.orphan_planner import OrphanPlanner
from things_sync.engine.plan_context import PlanContext
from things_sync.engine.plan_guards import findBlocks
from things_sync.engine.plan_input import PlanInput
from things_sync.engine.scope_filter import REASON_LABELS
from things_sync.engine.sync_action import (
    GOOGLE_COMPLETE,
    GOOGLE_CREATE,
    GOOGLE_MOVE,
    GOOGLE_REMOVE,
    GOOGLE_UPDATE,
    LINK_ADOPT,
    LINK_CLOSE,
    SyncAction,
)
from things_sync.engine.sync_plan import SyncPlan
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import STATE_CLOSED, SyncLink
from things_sync.things.things_task import ThingsTask

COMPLETED_REASONS: List[str] = ["in_complete", "out_complete", "both_completed", "completed"]
ADOPTION_REASONS: Dict[str, str] = {
    "footer": "Re-linked by the Things id stored in its notes",
    "title": "Linked to the existing Google task with the same title",
    "reopened": "Open again in Things: reusing its earlier Google task",
}
FIELD_LABELS: Dict[str, str] = {"title": "title", "notes": "notes", "due": "date", "status": "status"}


class SyncPlanner:
    """No I/O happens here; the same input always produces the same plan."""

    def plan(self, data: PlanInput) -> SyncPlan:
        context: PlanContext = PlanContext(data)
        inbound: InboundPlanner = InboundPlanner(context)
        orphans: OrphanPlanner = OrphanPlanner(context)
        orphans.findAdoptions()
        for things_uuid in sorted(context.in_scope):
            self.planInScope(context, inbound, context.in_scope[things_uuid])
        for things_uuid in sorted(context.active_links):
            if things_uuid not in context.in_scope:
                self.planDeparted(context, inbound, context.active_links[things_uuid])
        for things_uuid in sorted(context.inactive_links):
            self.planClosedLink(context, context.inactive_links[things_uuid])
        orphans.planUnlinked()
        ChecklistPlanner(context).plan()
        context.plan.blocks = findBlocks(context)
        context.plan.warnings = list(context.snapshot.warnings)
        context.plan.stats = self.buildStats(context)
        return context.plan

    # ---- to-dos that should be mirrored ---------------------------------------

    def planInScope(self, context: PlanContext, inbound: InboundPlanner, task: ThingsTask) -> None:
        link: Optional[SyncLink] = context.active_links.get(task.uuid)
        if link is not None:
            self.planLinked(context, inbound, task, link)
            return
        adopted: Optional[GoogleTask] = context.adoptions.get(task.uuid)
        if adopted is not None:
            self.planAdoption(context, task, adopted, context.adoption_via[task.uuid])
            return
        reusable: Optional[GoogleTask] = self.findReusable(context, task.uuid)
        if reusable is not None:
            self.planAdoption(context, task, reusable, "reopened")
            return
        self.planCreate(context, task, "New in Things (" + context.bucketLabel(task) + ")")

    def findReusable(self, context: PlanContext, things_uuid: str) -> Optional[GoogleTask]:
        """A to-do that was closed earlier and is open again reuses its old Google task."""
        closed: Optional[SyncLink] = context.inactive_links.get(things_uuid)
        if closed is None or closed.state != STATE_CLOSED:
            return None
        google_task: Optional[GoogleTask] = context.liveGoogleTask(closed.google_id)
        if google_task is None or google_task.id in context.claimed_google_ids:
            return None
        context.claimed_google_ids.add(google_task.id)
        return google_task

    def planCreate(self, context: PlanContext, task: ThingsTask, reason: str) -> None:
        if context.policy("out_create") != "auto":
            context.count("ignored_by_policy")
            return
        mapped: Dict[str, Any] = context.desired[task.uuid]
        if wasShortened(task, mapped):
            context.count("shortened")
        context.add(
            SyncAction(
                kind=GOOGLE_CREATE,
                things_uuid=task.uuid,
                google_list_id=context.targetList(task),
                title=task.title,
                reason=reason,
                change_type="out_create",
                payload={"content": contentOnly(mapped), "date_source": mapped["date_source"]},
            )
        )

    def planAdoption(self, context: PlanContext, task: ThingsTask, google_task: GoogleTask, via: str) -> None:
        context.add(
            SyncAction(
                kind=LINK_ADOPT,
                things_uuid=task.uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=task.title,
                reason=ADOPTION_REASONS[via],
                change_type="link",
                payload={"via": via, "content": google_task.content()},
            )
        )
        self.addMoveIfNeeded(context, task, google_task)
        fields: List[str] = changedFields(context.desired[task.uuid], google_task.content())
        self.addUpdate(context, task, google_task, fields, not google_task.isOpen(), "Brought in line with Things")

    def planLinked(self, context: PlanContext, inbound: InboundPlanner, task: ThingsTask, link: SyncLink) -> None:
        google_task: Optional[GoogleTask] = context.liveGoogleTask(link.google_id)
        if google_task is None:
            if inbound.planMissing(task, link):
                self.planCreate(context, task, "Deleted on Google, but Things wins: created again")
            return
        if not google_task.isOpen():
            inbound.planCompleted(task, link, google_task)
            return
        self.addMoveIfNeeded(context, task, google_task)
        outbound: List[str] = changedFields(context.desired[task.uuid], link.sent)
        send: List[str] = inbound.planEdits(task, link, google_task, outbound)
        self.addUpdate(context, task, google_task, send, False, "Changed in Things")

    def addMoveIfNeeded(self, context: PlanContext, task: ThingsTask, google_task: GoogleTask) -> None:
        target_list: str = context.targetList(task)
        if google_task.list_id == target_list:
            return
        if context.policy("out_move") != "auto":
            context.count("ignored_by_policy")
            return
        context.add(
            SyncAction(
                kind=GOOGLE_MOVE,
                things_uuid=task.uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=task.title,
                reason="Now in " + context.bucketLabel(task) + " in Things",
                change_type="out_move",
                payload={"to_list": target_list},
            )
        )

    def addUpdate(
        self, context: PlanContext, task: ThingsTask, google_task: GoogleTask, fields: List[str], reopen: bool, why: str
    ) -> None:
        if not fields and not reopen:
            return
        if context.policy("out_update") != "auto":
            context.count("ignored_by_policy")
            return
        mapped: Dict[str, Any] = context.desired[task.uuid]
        changes: List[str] = list(fields) + (["status"] if reopen else [])
        context.add(
            SyncAction(
                kind=GOOGLE_UPDATE,
                things_uuid=task.uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=task.title,
                reason=why + ": " + ", ".join(FIELD_LABELS[name] for name in changes),
                change_type="out_update",
                payload={
                    "content": {name: mapped[name] for name in fields},
                    "date_source": mapped["date_source"],
                    "reopen": reopen,
                    "changes": changes,
                },
            )
        )

    # ---- links whose to-do is no longer mirrored ------------------------------

    def planDeparted(self, context: PlanContext, inbound: InboundPlanner, link: SyncLink) -> None:
        google_task: Optional[GoogleTask] = context.liveGoogleTask(link.google_id)
        status: str = context.snapshot.statusOf(link.things_uuid)
        title: str = str(link.sent.get("title") or (google_task.title if google_task is not None else ""))
        if google_task is None:
            self.addLinkClose(context, link, title, "google_gone")
        elif status == "open":
            self.planOutOfScope(context, inbound, link, google_task, title)
        elif not google_task.isOpen():
            self.addLinkClose(context, link, title, "both_completed" if status == "completed" else status)
        elif status == "completed":
            self.addCompletion(context, link, google_task, title)
        else:
            self.addRemoval(context, link, google_task, title, status, "No longer in Things (" + status + ")")

    def planOutOfScope(
        self, context: PlanContext, inbound: InboundPlanner, link: SyncLink, google_task: GoogleTask, title: str
    ) -> None:
        task: ThingsTask = context.snapshot.tasks[link.things_uuid]
        if not google_task.isOpen():
            inbound.planCompleted(task, link, google_task)
            return
        label: str = REASON_LABELS.get(context.excluded.get(link.things_uuid, ""), "no longer synced")
        self.addRemoval(context, link, google_task, title, "out_of_scope", "No longer synced: " + label)

    def addLinkClose(self, context: PlanContext, link: SyncLink, title: str, why: str) -> None:
        context.add(
            SyncAction(
                kind=LINK_CLOSE,
                things_uuid=link.things_uuid,
                google_id=link.google_id,
                google_list_id=link.google_list_id,
                title=title,
                reason="Finished on both sides; nothing left to mirror",
                change_type="link",
                payload={"why": why},
            )
        )

    def addCompletion(self, context: PlanContext, link: SyncLink, google_task: GoogleTask, title: str) -> None:
        if context.policy("out_complete") != "auto":
            context.count("ignored_by_policy")
            return
        remove: bool = context.config.completion_on_google == "remove"
        context.add(
            SyncAction(
                kind=GOOGLE_REMOVE if remove else GOOGLE_COMPLETE,
                things_uuid=link.things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=title,
                reason="Completed in Things",
                change_type="out_complete",
                payload={"why": "completed"},
            )
        )

    def addRemoval(
        self, context: PlanContext, link: SyncLink, google_task: GoogleTask, title: str, why: str, reason: str
    ) -> None:
        if context.policy("out_remove") != "auto":
            context.count("ignored_by_policy")
            return
        context.add(
            SyncAction(
                kind=GOOGLE_REMOVE,
                things_uuid=link.things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=title,
                reason=reason,
                change_type="out_remove",
                payload={"why": why},
            )
        )

    # ---- closed links: reopened on Google -------------------------------------

    def planClosedLink(self, context: PlanContext, link: SyncLink) -> None:
        """A task completed earlier that someone unchecked on Google."""
        if link.state != STATE_CLOSED or link.closed_reason not in COMPLETED_REASONS:
            return
        google_task: Optional[GoogleTask] = context.liveGoogleTask(link.google_id)
        if google_task is None or not google_task.isOpen() or google_task.id in context.claimed_google_ids:
            return
        if context.snapshot.statusOf(link.things_uuid) != "completed":
            return
        title: str = str(link.sent.get("title") or google_task.title)
        if context.policy("in_reopen") == "queue":
            context.addReview(
                review_kind="in_reopen",
                fingerprint="reopened:" + link.things_uuid + ":" + google_task.id + ":" + google_task.updated,
                title=title,
                reason="Unchecked on Google; completed in Things",
                detail={},
                things_uuid=link.things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
            )
            return
        context.add(
            SyncAction(
                kind=GOOGLE_COMPLETE,
                things_uuid=link.things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=title,
                reason="Unchecked on Google, but Things wins: completed again",
                change_type="in_reopen",
                payload={"why": "completed"},
            )
        )

    # ---- statistics -----------------------------------------------------------

    def buildStats(self, context: PlanContext) -> Dict[str, Any]:
        excluded_counts: Dict[str, int] = {}
        for reason in context.excluded.values():
            excluded_counts[reason] = excluded_counts.get(reason, 0) + 1
        google_tasks: List[GoogleTask] = [task for task in context.google_by_id.values() if not task.deleted]
        in_scope_by_bucket: Dict[str, int] = {}
        for task in context.in_scope.values():
            in_scope_by_bucket[task.bucket] = in_scope_by_bucket.get(task.bucket, 0) + 1
        stats: Dict[str, Any] = {
            "things_open": len(context.snapshot.tasks),
            "in_scope": len(context.in_scope),
            "in_scope_by_bucket": in_scope_by_bucket,
            "excluded": excluded_counts,
            "google_total": len(google_tasks),
            "google_open": sum(1 for task in google_tasks if task.isOpen()),
            "links_active": len(context.active_links),
            "by_kind": context.plan.countByKind(),
            "things_diagnostics": {
                key: value for key, value in context.snapshot.diagnostics.items() if key != "mismatch_samples"
            },
        }
        stats.update(context.counters)
        return stats
