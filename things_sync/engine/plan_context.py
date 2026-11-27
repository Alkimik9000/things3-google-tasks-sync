"""Indexes and the growing plan shared by the planner's parts."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

from things_sync.config.sync_config import BUCKET_LABELS, SyncConfig
from things_sync.engine.field_mapper import composeContent, extractItemUuid
from things_sync.engine.plan_input import PlanInput
from things_sync.engine.scope_filter import exclusionReason
from things_sync.engine.sync_action import REVIEW, SyncAction
from things_sync.engine.sync_plan import SyncPlan
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import STATE_EXCLUDED, SyncLink
from things_sync.things.things_snapshot import ThingsSnapshot
from things_sync.things.things_task import ThingsTask


class PlanContext:
    """Built once per planning pass from a ``PlanInput``; nothing here does I/O."""

    def __init__(self, data: PlanInput) -> None:
        self.config: SyncConfig = data.config
        self.snapshot: ThingsSnapshot = data.snapshot
        self.review_status: Dict[str, str] = data.review_status
        self.baselined_lists: Set[str] = set(data.baselined_lists)
        self.previous_in_scope: Optional[int] = data.previous_in_scope
        self.plan: SyncPlan = SyncPlan()
        self.counters: Dict[str, int] = {}
        self.google_by_id: Dict[str, GoogleTask] = {}
        self.active_links: Dict[str, SyncLink] = {}
        self.inactive_links: Dict[str, SyncLink] = {}
        self.linked_google_ids: Set[str] = set()
        self.in_scope: Dict[str, ThingsTask] = {}
        self.excluded: Dict[str, str] = {}
        self.desired: Dict[str, Dict[str, Any]] = {}
        self.adoptions: Dict[str, GoogleTask] = {}
        self.adoption_via: Dict[str, str] = {}
        self.claimed_google_ids: Set[str] = set()
        self.item_google_ids: Set[str] = set()
        self.item_children: Dict[str, List[GoogleTask]] = {}
        self.stray_items: List[GoogleTask] = []
        self.indexGoogle(data.google_tasks)
        self.indexChecklistSubtasks()
        self.indexLinks(data.links)
        self.indexThings()

    def indexGoogle(self, google_tasks: Dict[str, List[GoogleTask]]) -> None:
        for tasks in google_tasks.values():
            for task in tasks:
                self.google_by_id[task.id] = task

    def indexChecklistSubtasks(self) -> None:
        """Sort the subtasks this app generated into 'under their task' and 'stray'.

        They are recognised by their marker, never by stored state, and are kept
        away from capture, adoption and the review queue.
        """
        for task in self.google_by_id.values():
            if extractItemUuid(task.notes) is None:
                continue
            self.item_google_ids.add(task.id)
            if task.deleted:
                continue
            parent: Optional[GoogleTask] = self.google_by_id.get(task.parent or "")
            if parent is not None and not parent.deleted and parent.list_id == task.list_id:
                self.item_children.setdefault(parent.id, []).append(task)
            elif task.isOpen():
                self.stray_items.append(task)

    def indexLinks(self, links: List[SyncLink]) -> None:
        for link in links:
            self.linked_google_ids.add(link.google_id)
            if link.isActive():
                self.active_links[link.things_uuid] = link
            else:
                self.inactive_links[link.things_uuid] = link

    def indexThings(self) -> None:
        for uuid, task in self.snapshot.tasks.items():
            reason: str = exclusionReason(task, self.config)
            inactive: Optional[SyncLink] = self.inactive_links.get(uuid)
            if not reason and inactive is not None and inactive.state == STATE_EXCLUDED:
                reason = "unlinked_by_user"
            if reason:
                self.excluded[uuid] = reason
                continue
            self.in_scope[uuid] = task
            self.desired[uuid] = composeContent(task, self.config)

    # ---- lookups --------------------------------------------------------------

    def liveGoogleTask(self, google_id: str) -> Optional[GoogleTask]:
        """Return the Google task unless it is gone or deleted."""
        task: Optional[GoogleTask] = self.google_by_id.get(google_id)
        return None if task is None or task.deleted else task

    def targetList(self, task: ThingsTask) -> str:
        return self.config.list_bindings.get(task.bucket, "")

    def bucketLabel(self, task: ThingsTask) -> str:
        return BUCKET_LABELS.get(task.bucket, task.bucket)

    def policy(self, change_type: str) -> str:
        return self.config.policyFor(change_type)

    # ---- output ---------------------------------------------------------------

    def add(self, action: SyncAction) -> None:
        self.plan.actions.append(action)

    def count(self, name: str, amount: int = 1) -> None:
        self.counters[name] = self.counters.get(name, 0) + amount

    def addReview(
        self,
        review_kind: str,
        fingerprint: str,
        title: str,
        reason: str,
        detail: Dict[str, Any],
        things_uuid: str = "",
        google_id: str = "",
        google_list_id: str = "",
    ) -> None:
        """Queue a decision for the user, once per distinct situation."""
        self.plan.review_fingerprints.append(fingerprint)
        known_status: Optional[str] = self.review_status.get(fingerprint)
        if known_status is not None:
            self.count("review_waiting" if known_status == "open" else "review_settled")
            return
        payload: Dict[str, Any] = {"review_kind": review_kind, "fingerprint": fingerprint, "detail": detail}
        self.add(
            SyncAction(
                kind=REVIEW,
                things_uuid=things_uuid,
                google_id=google_id,
                google_list_id=google_list_id,
                title=title,
                reason=reason,
                change_type=review_kind,
                payload=payload,
            )
        )
