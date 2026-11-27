"""Plans what to do about changes made on the Google side of a linked pair."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from things_sync.engine.field_mapper import NOTES_MARKER, changedFields, extractUserNotes
from things_sync.engine.plan_context import PlanContext
from things_sync.engine.sync_action import GOOGLE_UPDATE, THINGS_COMPLETE, THINGS_UPDATE, SyncAction
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import SyncLink
from things_sync.things.things_task import ThingsTask
from things_sync.utils import hashJson, normaliseText

EDIT_CHANGE_TYPES: Dict[str, str] = {"title": "in_edit_title", "notes": "in_edit_notes", "due": "in_edit_date"}
FIELD_LABELS: Dict[str, str] = {"title": "title", "notes": "notes", "due": "date"}


class InboundPlanner:
    """Completions, edits and deletions seen on Google, each handled per the user's policy."""

    def __init__(self, context: PlanContext) -> None:
        self.context: PlanContext = context

    # ---- deletion -------------------------------------------------------------

    def planMissing(self, task: ThingsTask, link: SyncLink) -> bool:
        """Handle a linked Google task that is gone. Returns True when it should be recreated."""
        if self.context.policy("in_delete") == "ignore":
            return True
        self.context.addReview(
            review_kind="in_delete",
            fingerprint="deleted:" + task.uuid + ":" + link.google_id,
            title=task.title,
            reason="Deleted on Google (or moved to a list that is not synced); still open in Things",
            detail={"things_bucket": task.bucket},
            things_uuid=task.uuid,
            google_id=link.google_id,
            google_list_id=link.google_list_id,
        )
        return False

    # ---- completion -----------------------------------------------------------

    def planCompleted(self, task: ThingsTask, link: SyncLink, google_task: GoogleTask) -> None:
        """Handle a Google task that was checked off while the to-do is open in Things."""
        disposition: str = self.context.policy("in_complete")
        if disposition == "auto":
            self.context.add(
                SyncAction(
                    kind=THINGS_COMPLETE,
                    things_uuid=task.uuid,
                    google_id=google_task.id,
                    google_list_id=google_task.list_id,
                    title=task.title,
                    reason="Completed on Google",
                    change_type="in_complete",
                )
            )
        elif disposition == "queue":
            self.context.addReview(
                review_kind="in_complete",
                fingerprint="completed:" + task.uuid + ":" + google_task.id,
                title=task.title,
                reason="Completed on Google; still open in Things",
                detail={},
                things_uuid=task.uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
            )
        else:
            self.context.add(
                SyncAction(
                    kind=GOOGLE_UPDATE,
                    things_uuid=task.uuid,
                    google_id=google_task.id,
                    google_list_id=google_task.list_id,
                    title=task.title,
                    reason="Completed on Google, but Things wins: reopened on Google",
                    change_type="in_complete",
                    payload={"content": {}, "reopen": True, "changes": ["status"]},
                )
            )

    # ---- edits ----------------------------------------------------------------

    def planEdits(self, task: ThingsTask, link: SyncLink, google_task: GoogleTask, outbound: List[str]) -> List[str]:
        """Handle edits made on Google. Returns the fields that should be sent to Google now."""
        inbound: List[str] = changedFields(google_task.content(), link.echo) if link.echo else []
        if not inbound:
            return list(outbound)
        held: List[str] = []
        reverted: List[str] = []
        accepted: Dict[str, Any] = {}
        for field_name in inbound:
            disposition: str = self.dispositionFor(field_name, task, link, google_task, outbound)
            if disposition == "auto":
                accepted[field_name] = self.thingsValue(field_name, link, google_task)
            elif disposition == "queue":
                held.append(field_name)
                self.queueEdit(field_name, task, link, google_task, field_name in outbound)
            else:
                reverted.append(field_name)
        if accepted:
            self.addThingsUpdate(task, google_task, accepted)
        skip: List[str] = held + list(accepted.keys())
        send: List[str] = [name for name in outbound if name not in skip]
        return send + [name for name in reverted if name not in send]

    def dispositionFor(
        self, field_name: str, task: ThingsTask, link: SyncLink, google_task: GoogleTask, outbound: List[str]
    ) -> str:
        if field_name == "notes" and self.isGeneratedSectionOnly(task, google_task):
            return "ignore"
        change_type: str = "conflict" if field_name in outbound else EDIT_CHANGE_TYPES[field_name]
        disposition: str = self.context.policy(change_type)
        if disposition == "auto" and not self.canApplyAutomatically(field_name, link, google_task):
            return "queue"
        return disposition

    def isGeneratedSectionOnly(self, task: ThingsTask, google_task: GoogleTask) -> bool:
        """True when only the generated Things section was touched, not the user's notes."""
        return extractUserNotes(google_task.notes) == normaliseText(task.notes)

    def wasShortened(self, link: SyncLink) -> bool:
        return NOTES_MARKER in str(link.sent.get("notes", ""))

    def dateTarget(self, link: SyncLink) -> str:
        """Which Things date a Google date edit refers to; empty when it is ambiguous."""
        if link.date_source in ["deadline", "when"]:
            return link.date_source
        capture_mode: str = self.context.config.capture_date_as
        return capture_mode if capture_mode in ["deadline", "when"] else ""

    def canApplyAutomatically(self, field_name: str, link: SyncLink, google_task: GoogleTask) -> bool:
        if field_name == "title":
            return bool(google_task.title.strip())
        if field_name == "notes":
            return not self.wasShortened(link)
        return bool(google_task.due) and bool(self.dateTarget(link))

    def thingsValue(self, field_name: str, link: SyncLink, google_task: GoogleTask) -> Any:
        if field_name == "title":
            return google_task.title.strip()
        if field_name == "notes":
            return extractUserNotes(google_task.notes)
        return {"target": self.dateTarget(link), "date": google_task.due}

    def addThingsUpdate(self, task: ThingsTask, google_task: GoogleTask, accepted: Dict[str, Any]) -> None:
        labels: List[str] = [FIELD_LABELS[name] for name in accepted]
        self.context.add(
            SyncAction(
                kind=THINGS_UPDATE,
                things_uuid=task.uuid,
                google_id=google_task.id,
                google_list_id=google_task.list_id,
                title=task.title,
                reason="Edited on Google: " + ", ".join(labels),
                change_type="in_edit",
                payload={"fields": accepted, "google_values": {name: google_task.content()[name] for name in accepted}},
            )
        )

    def queueEdit(
        self, field_name: str, task: ThingsTask, link: SyncLink, google_task: GoogleTask, is_conflict: bool
    ) -> None:
        things_value: Optional[str] = self.displayThingsValue(field_name, task)
        google_value: Optional[str] = self.displayGoogleValue(field_name, google_task)
        label: str = FIELD_LABELS[field_name]
        reason: str = (
            ("Changed in both places: " + label) if is_conflict else ("Edited on Google: " + label)
        )
        self.context.addReview(
            review_kind="conflict" if is_conflict else EDIT_CHANGE_TYPES[field_name],
            fingerprint="edit:" + task.uuid + ":" + field_name + ":" + hashJson([google_value, things_value]),
            title=task.title,
            reason=reason,
            detail={
                "field": field_name,
                "things_value": things_value,
                "google_value": google_value,
                "conflict": is_conflict,
                "date_target": self.dateTarget(link) if field_name == "due" else "",
                "shortened": field_name == "notes" and self.wasShortened(link),
            },
            things_uuid=task.uuid,
            google_id=google_task.id,
            google_list_id=google_task.list_id,
        )

    def displayThingsValue(self, field_name: str, task: ThingsTask) -> Optional[str]:
        if field_name == "title":
            return task.title
        if field_name == "notes":
            return normaliseText(task.notes)
        return self.context.desired[task.uuid]["due"] if task.uuid in self.context.desired else None

    def displayGoogleValue(self, field_name: str, google_task: GoogleTask) -> Optional[str]:
        if field_name == "title":
            return google_task.title
        if field_name == "notes":
            return extractUserNotes(google_task.notes)
        return google_task.due
