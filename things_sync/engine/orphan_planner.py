"""Plans what to do with Google tasks that have no remembered link."""

from __future__ import annotations

from typing import Dict, List, Optional

from things_sync.engine.field_mapper import extractFooterUuid, extractUserNotes
from things_sync.engine.plan_context import PlanContext
from things_sync.engine.sync_action import GOOGLE_COMPLETE, GOOGLE_REMOVE, THINGS_CAPTURE, SyncAction
from things_sync.google.google_task import GoogleTask


def titleKey(title: str) -> str:
    """Normalise a title for exact matching (case and spacing ignored)."""
    return " ".join(title.split()).casefold()


class OrphanPlanner:
    """Re-links by identity footer, adopts unique title matches on a list's first sync,
    captures new phone tasks, and never deletes anything it cannot attribute to Things."""

    def __init__(self, context: PlanContext) -> None:
        self.context: PlanContext = context

    def unlinkedTasks(self) -> List[GoogleTask]:
        context: PlanContext = self.context
        tasks: List[GoogleTask] = [
            task
            for task in context.google_by_id.values()
            if not task.deleted
            and task.id not in context.linked_google_ids
            and task.id not in context.item_google_ids
        ]
        return sorted(tasks, key=lambda task: (not task.isOpen(), task.list_id, task.id))

    # ---- adoption -------------------------------------------------------------

    def findAdoptions(self) -> None:
        """Decide which unlinked Google tasks belong to which unlinked Things to-dos."""
        unlinked: List[GoogleTask] = self.unlinkedTasks()
        self.adoptByFooter(unlinked)
        self.adoptByTitle(unlinked)

    def needsLink(self, things_uuid: str) -> bool:
        context: PlanContext = self.context
        return (
            things_uuid in context.in_scope
            and things_uuid not in context.active_links
            and things_uuid not in context.adoptions
        )

    def adopt(self, things_uuid: str, google_task: GoogleTask, via: str) -> None:
        self.context.adoptions[things_uuid] = google_task
        self.context.adoption_via[things_uuid] = via
        self.context.claimed_google_ids.add(google_task.id)

    def adoptByFooter(self, unlinked: List[GoogleTask]) -> None:
        for google_task in unlinked:
            things_uuid: Optional[str] = extractFooterUuid(google_task.notes)
            if things_uuid and self.needsLink(things_uuid):
                self.adopt(things_uuid, google_task, "footer")

    def adoptByTitle(self, unlinked: List[GoogleTask]) -> None:
        """Only on a list's first sync, and only when the title is unique on both sides."""
        context: PlanContext = self.context
        google_by_title: Dict[str, List[GoogleTask]] = {}
        for google_task in unlinked:
            if self.isTitleCandidate(google_task):
                google_by_title.setdefault(titleKey(google_task.title), []).append(google_task)
        things_by_title: Dict[str, List[str]] = {}
        for things_uuid, task in context.in_scope.items():
            things_by_title.setdefault(titleKey(task.title), []).append(things_uuid)
        for key, things_uuids in sorted(things_by_title.items()):
            matches: List[GoogleTask] = google_by_title.get(key, [])
            if key and len(things_uuids) == 1 and len(matches) == 1 and self.needsLink(things_uuids[0]):
                self.adopt(things_uuids[0], matches[0], "title")

    def isTitleCandidate(self, google_task: GoogleTask) -> bool:
        context: PlanContext = self.context
        return (
            google_task.isOpen()
            and google_task.id not in context.claimed_google_ids
            and google_task.list_id not in context.baselined_lists
            and not google_task.parent
            and extractFooterUuid(google_task.notes) is None
        )

    # ---- everything that was not adopted --------------------------------------

    def planUnlinked(self) -> None:
        for google_task in self.unlinkedTasks():
            if google_task.id in self.context.claimed_google_ids:
                continue
            if not google_task.isOpen():
                self.context.count("google_completed_unlinked")
                continue
            things_uuid: Optional[str] = extractFooterUuid(google_task.notes)
            if things_uuid:
                self.planStaleMirror(google_task, things_uuid)
            else:
                self.planForeign(google_task)

    def planStaleMirror(self, google_task: GoogleTask, things_uuid: str) -> None:
        """An open Google task carrying a Things id, but without a link."""
        context: PlanContext = self.context
        status: str = context.snapshot.statusOf(things_uuid)
        if status == "missing":
            self.queueLeftover(google_task, "Carries a Things id this database does not know")
        elif status == "open" and things_uuid in context.in_scope:
            context.addReview(
                review_kind="duplicate",
                fingerprint="duplicate:" + google_task.id,
                title=google_task.title,
                reason="A second Google copy of a to-do that is already linked",
                detail={"notes": extractUserNotes(google_task.notes), "due": google_task.due},
                things_uuid=things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
            )
        elif status == "completed":
            self.addStaleCompletion(google_task, things_uuid)
        else:
            why: str = "out_of_scope" if status == "open" else status
            self.addStaleRemoval(google_task, things_uuid, why)

    def addStaleCompletion(self, google_task: GoogleTask, things_uuid: str) -> None:
        context: PlanContext = self.context
        if context.policy("out_complete") != "auto":
            context.count("ignored_by_policy")
            return
        remove: bool = context.config.completion_on_google == "remove"
        context.add(
            SyncAction(
                kind=GOOGLE_REMOVE if remove else GOOGLE_COMPLETE,
                things_uuid=things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=google_task.title,
                reason="Completed in Things",
                change_type="out_complete",
                payload={"why": "completed"},
            )
        )

    def addStaleRemoval(self, google_task: GoogleTask, things_uuid: str, why: str) -> None:
        context: PlanContext = self.context
        if context.policy("out_remove") != "auto":
            context.count("ignored_by_policy")
            return
        context.add(
            SyncAction(
                kind=GOOGLE_REMOVE,
                things_uuid=things_uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=google_task.title,
                reason="No longer mirrored from Things (" + why.replace("_", " ") + ")",
                change_type="out_remove",
                payload={"why": why},
            )
        )

    def planForeign(self, google_task: GoogleTask) -> None:
        """An open Google task that never came from Things."""
        context: PlanContext = self.context
        if google_task.parent:
            context.count("google_subtasks_skipped")
            return
        if not google_task.title.strip():
            context.count("google_blank_skipped")
            return
        if self.alreadyDecided(google_task):
            return
        if google_task.list_id not in context.baselined_lists:
            self.queueLeftover(google_task, "Was already in this Google list before the first sync")
            return
        self.planCapture(google_task)

    def alreadyDecided(self, google_task: GoogleTask) -> bool:
        """True when this Google task is waiting in Review or was settled there before."""
        for review_kind, prefix in [("leftover", "leftover:"), ("in_capture", "capture:")]:
            fingerprint: str = prefix + google_task.id
            if fingerprint in self.context.review_status:
                self.context.addReview(review_kind, fingerprint, google_task.title, "", {})
                return True
        return False

    def queueLeftover(self, google_task: GoogleTask, reason: str) -> None:
        self.context.addReview(
            review_kind="leftover",
            fingerprint="leftover:" + google_task.id,
            title=google_task.title,
            reason=reason,
            detail={"notes": extractUserNotes(google_task.notes), "due": google_task.due},
            google_id=google_task.id,
            google_list_id=google_task.list_id,
        )

    def planCapture(self, google_task: GoogleTask) -> None:
        context: PlanContext = self.context
        disposition: str = context.policy("in_capture")
        if disposition == "ignore":
            context.count("ignored_by_policy")
        elif disposition == "queue":
            context.addReview(
                review_kind="in_capture",
                fingerprint="capture:" + google_task.id,
                title=google_task.title,
                reason="New on Google",
                detail={"notes": extractUserNotes(google_task.notes), "due": google_task.due},
                google_id=google_task.id,
                google_list_id=google_task.list_id,
            )
        else:
            context.add(
                SyncAction(
                    kind=THINGS_CAPTURE,
                    google_id=google_task.id,
                    google_list_id=google_task.list_id,
                    title=google_task.title,
                    reason="New on Google: add to the Things Inbox",
                    change_type="in_capture",
                    payload={
                        "title": google_task.title.strip(),
                        "notes": extractUserNotes(google_task.notes),
                        "due": google_task.due,
                        "google_content": google_task.content(),
                    },
                )
            )
