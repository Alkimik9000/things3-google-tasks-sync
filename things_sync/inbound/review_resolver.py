"""Carries out the user's decisions on review items."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from things_sync.config.sync_config import SyncConfig
from things_sync.engine.field_mapper import composeContent, contentOnly, extractUserNotes
from things_sync.engine.run_lock import RunLock
from things_sync.engine.scope_filter import exclusionReason
from things_sync.engine.sync_action import (
    GOOGLE_COMPLETE,
    GOOGLE_CREATE,
    GOOGLE_REMOVE,
    GOOGLE_UPDATE,
    KIND_LABELS,
    THINGS_CAPTURE,
    THINGS_COMPLETE,
    THINGS_REOPEN,
    THINGS_UPDATE,
    SyncAction,
)
from things_sync.engine.sync_executor import SyncExecutor
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import STATE_EXCLUDED, SyncLink
from things_sync.sync_error import SyncError
from things_sync.things.things_task import ThingsTask
from things_sync.utils import appFile

EDIT_CHOICES: List[str] = ["accept_google", "keep_things", "leave_both"]
REVIEW_CHOICES: Dict[str, List[str]] = {
    "in_edit_title": EDIT_CHOICES,
    "in_edit_notes": EDIT_CHOICES,
    "in_edit_date": EDIT_CHOICES,
    "conflict": EDIT_CHOICES,
    "in_complete": ["complete_things", "reopen_google"],
    "in_delete": ["restore_google", "complete_things", "stop_syncing"],
    "in_reopen": ["reopen_things", "complete_google"],
    "in_capture": ["capture", "keep_google", "delete_google"],
    "leftover": ["capture", "keep_google", "delete_google"],
    "duplicate": ["delete_google", "keep_google"],
}
# Decisions that change Things in a way the next sync still has to carry over to Google.
FOLLOW_UP_CHOICES: List[str] = ["accept_google", "reopen_things", "capture"]
CHOICE_LABELS: Dict[str, str] = {
    "accept_google": "Use the Google version in Things",
    "keep_things": "Keep the Things version (overwrite Google)",
    "leave_both": "Leave both as they are",
    "complete_things": "Complete in Things",
    "reopen_google": "Reopen on Google",
    "restore_google": "Put it back on Google",
    "stop_syncing": "Stop syncing this to-do",
    "reopen_things": "Reopen in Things",
    "complete_google": "Complete again on Google",
    "capture": "Add to the Things Inbox",
    "keep_google": "Leave on Google, don't ask again",
    "delete_google": "Delete from Google",
}


class ReviewResolver:
    """Each decision becomes ordinary journaled actions, run under the same lock as a sync."""

    def __init__(
        self,
        config_store: Any,
        store: Any,
        things_reader: Any,
        google_client: Any,
        things_writer: Optional[Any] = None,
        title_translator: Optional[Any] = None,
    ) -> None:
        self.config_store: Any = config_store
        self.store: Any = store
        self.things_reader: Any = things_reader
        self.google_client: Any = google_client
        self.things_writer: Optional[Any] = things_writer
        self.title_translator: Optional[Any] = title_translator
        self.config: SyncConfig = SyncConfig()
        self.snapshot: Any = None
        self.builders: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], List[SyncAction]]] = {
            "accept_google": self.buildAcceptGoogle,
            "keep_things": self.buildKeepThings,
            "leave_both": self.buildLeaveBoth,
            "complete_things": self.buildCompleteThings,
            "reopen_google": self.buildReopenGoogle,
            "restore_google": self.buildRestoreGoogle,
            "stop_syncing": self.buildStopSyncing,
            "reopen_things": self.buildReopenThings,
            "complete_google": self.buildCompleteGoogle,
            "capture": self.buildCapture,
            "keep_google": self.buildNothing,
            "delete_google": self.buildDeleteGoogle,
        }

    # ---- entry point ----------------------------------------------------------

    def resolve(self, item_ids: List[int], choice: str, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Apply one choice to several items; items that fail stay open with a reason."""
        with RunLock(appFile("run.lock")):
            self.config = self.config_store.load()
            self.snapshot = None
            run_id: int = self.store.startRun("review", "manual", self.config.syncHash())
            executor: SyncExecutor = SyncExecutor(
                self.google_client, self.store, self.config, self.things_writer, self.title_translator
            )
            executor.run_id = run_id
            resolved: List[int] = []
            failed: List[Dict[str, Any]] = []
            for item_id in item_ids:
                try:
                    self.resolveOne(run_id, executor, item_id, choice, options or {})
                    resolved.append(item_id)
                except SyncError as error:
                    failed.append({"id": item_id, "error": error.message})
                    self.store.addEvent("error", "Review decision failed. " + error.message, run_id)
            summary: Dict[str, Any] = {"done": len(resolved), "failed": len(failed), "choice": choice}
            self.store.finishRun(run_id, "partial" if failed else "ok", summary)
            sync_suggested: bool = bool(resolved) and choice in FOLLOW_UP_CHOICES
            return {"resolved": resolved, "failed": failed, "run_id": run_id, "sync_suggested": sync_suggested}

    def resolveOne(self, run_id: int, executor: SyncExecutor, item_id: int, choice: str, options: Dict[str, Any]) -> None:
        item: Optional[Dict[str, Any]] = self.store.getReviewItem(item_id)
        if item is None or item["status"] != "open":
            raise SyncError("not_found", "This review item is no longer open.")
        if choice not in REVIEW_CHOICES.get(item["kind"], []):
            raise SyncError("config_invalid", "That choice does not apply to this item.")
        actions: List[SyncAction] = self.builders[choice](item, options)
        action_ids: List[int] = self.store.recordActions(run_id, actions, first_seq=item_id * 10)
        for action, action_id in zip(actions, action_ids):
            self.executeAction(run_id, executor, action, action_id)
        self.store.resolveReviewItem(item_id, choice)
        self.store.addEvent("info", "Review: " + CHOICE_LABELS[choice] + ": " + item["title"], run_id)

    def executeAction(self, run_id: int, executor: SyncExecutor, action: SyncAction, action_id: int) -> None:
        try:
            created: Dict[str, str] = executor.execute(action)
        except SyncError as error:
            self.store.updateAction(action_id, "failed", error.message)
            raise
        self.store.updateAction(action_id, "done", "", created.get("google_id", ""), created.get("things_uuid", ""))
        self.store.addEvent("info", KIND_LABELS.get(action.kind, action.kind) + ": " + action.title, run_id)

    # ---- lookups --------------------------------------------------------------

    def readSnapshot(self) -> Any:
        """Read Things once per batch, and only when a decision needs it."""
        if self.snapshot is None:
            self.snapshot = self.things_reader.read()
        return self.snapshot

    def linkOf(self, item: Dict[str, Any]) -> SyncLink:
        link: Optional[SyncLink] = self.store.getLink(item["things_uuid"])
        if link is None:
            raise SyncError("not_found", "This to-do is no longer linked; run a sync to refresh the list.")
        return link

    def googleTaskOf(self, google_list_id: str, google_id: str) -> GoogleTask:
        google_task: GoogleTask = self.google_client.getTask(google_list_id, google_id)
        if google_task.deleted:
            raise SyncError("not_found", "The Google task no longer exists.")
        return google_task

    def linkedGoogleTask(self, item: Dict[str, Any]) -> GoogleTask:
        link: SyncLink = self.linkOf(item)
        return self.googleTaskOf(link.google_list_id, link.google_id)

    def thingsTaskOf(self, item: Dict[str, Any]) -> ThingsTask:
        task: Optional[ThingsTask] = self.readSnapshot().tasks.get(item["things_uuid"])
        if task is None:
            raise SyncError("not_found", "This to-do is no longer open in Things.")
        return task

    def fieldOf(self, item: Dict[str, Any]) -> str:
        return str(item["detail"].get("field", ""))

    def makeAction(self, kind: str, item: Dict[str, Any], payload: Dict[str, Any], google_task: Optional[GoogleTask] = None) -> SyncAction:
        return SyncAction(
            kind=kind,
            things_uuid=item["things_uuid"],
            google_id=google_task.id if google_task is not None else item["google_id"],
            google_list_id=google_task.list_id if google_task is not None else item["google_list_id"],
            title=item["title"],
            reason="Decided in Review",
            change_type=item["kind"],
            payload=payload,
        )

    # ---- edits and conflicts --------------------------------------------------

    def acceptedValue(self, item: Dict[str, Any], google_task: GoogleTask, options: Dict[str, Any]) -> Any:
        field_name: str = self.fieldOf(item)
        if field_name == "title":
            if not google_task.title.strip():
                raise SyncError("blocked", "The Google title is empty; a to-do needs a title.")
            return google_task.title.strip()
        if field_name == "notes":
            if item["detail"].get("shortened"):
                raise SyncError(
                    "blocked", "This note was shortened to fit Google. Accepting it would cut the note in Things."
                )
            return extractUserNotes(google_task.notes)
        target: str = str(options.get("date_target") or item["detail"].get("date_target") or "")
        if target not in ["deadline", "when"]:
            raise SyncError("config_invalid", "Choose whether the date is a deadline or a When date.")
        if not google_task.due and target == "when":
            raise SyncError("blocked", "Removing a When date is not done automatically; change it in Things.")
        return {"target": target, "date": google_task.due}

    def buildAcceptGoogle(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        google_task: GoogleTask = self.linkedGoogleTask(item)
        field_name: str = self.fieldOf(item)
        payload: Dict[str, Any] = {
            "fields": {field_name: self.acceptedValue(item, google_task, options)},
            "google_values": {field_name: google_task.content()[field_name]},
        }
        return [self.makeAction(THINGS_UPDATE, item, payload, google_task)]

    def buildKeepThings(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        google_task: GoogleTask = self.linkedGoogleTask(item)
        mapped: Dict[str, Any] = composeContent(self.thingsTaskOf(item), self.config)
        field_name: str = self.fieldOf(item)
        payload: Dict[str, Any] = {
            "content": {field_name: mapped[field_name]},
            "date_source": mapped["date_source"],
            "reopen": False,
            "changes": [field_name],
        }
        return [self.makeAction(GOOGLE_UPDATE, item, payload, google_task)]

    def buildLeaveBoth(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        """Remember both current values as agreed, so neither side is overwritten."""
        google_task: GoogleTask = self.linkedGoogleTask(item)
        mapped: Dict[str, Any] = composeContent(self.thingsTaskOf(item), self.config)
        field_name: str = self.fieldOf(item)
        link: SyncLink = self.linkOf(item)
        link.sent[field_name] = mapped[field_name]
        link.echo[field_name] = google_task.content()[field_name]
        self.store.saveLink(link)
        return []

    # ---- completion, deletion, reopening --------------------------------------

    def buildCompleteThings(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        self.thingsTaskOf(item)
        link: SyncLink = self.linkOf(item)
        action: SyncAction = self.makeAction(THINGS_COMPLETE, item, {})
        action.google_id = link.google_id
        return [action]

    def buildReopenGoogle(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        google_task: GoogleTask = self.linkedGoogleTask(item)
        payload: Dict[str, Any] = {"content": {}, "reopen": True, "changes": ["status"]}
        return [self.makeAction(GOOGLE_UPDATE, item, payload, google_task)]

    def buildRestoreGoogle(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        task: ThingsTask = self.thingsTaskOf(item)
        if exclusionReason(task, self.config):
            raise SyncError("blocked", "This to-do is no longer in a synced list, so it has no place on Google.")
        mapped: Dict[str, Any] = composeContent(task, self.config)
        action: SyncAction = self.makeAction(
            GOOGLE_CREATE, item, {"content": contentOnly(mapped), "date_source": mapped["date_source"]}
        )
        action.google_id = ""
        action.google_list_id = self.config.list_bindings[task.bucket]
        return [action]

    def buildStopSyncing(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        self.linkOf(item)
        self.store.closeLink(item["things_uuid"], "unlinked_by_user", STATE_EXCLUDED)
        return []

    def buildReopenThings(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        if self.readSnapshot().statusOf(item["things_uuid"]) != "completed":
            raise SyncError("not_found", "This to-do is no longer completed in Things.")
        return [self.makeAction(THINGS_REOPEN, item, {})]

    def buildCompleteGoogle(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        google_task: GoogleTask = self.googleTaskOf(item["google_list_id"], item["google_id"])
        return [self.makeAction(GOOGLE_COMPLETE, item, {"why": "completed"}, google_task)]

    # ---- Google tasks that never came from Things -----------------------------

    def buildCapture(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        google_task: GoogleTask = self.googleTaskOf(item["google_list_id"], item["google_id"])
        if not google_task.isOpen():
            raise SyncError("not_found", "This Google task is already completed.")
        payload: Dict[str, Any] = {
            "title": google_task.title.strip(),
            "notes": extractUserNotes(google_task.notes),
            "due": google_task.due,
            "google_content": google_task.content(),
        }
        action: SyncAction = self.makeAction(THINGS_CAPTURE, item, payload, google_task)
        action.things_uuid = ""
        return [action]

    def buildNothing(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        return []

    def buildDeleteGoogle(self, item: Dict[str, Any], options: Dict[str, Any]) -> List[SyncAction]:
        action: SyncAction = self.makeAction(GOOGLE_REMOVE, item, {"why": "user_choice"})
        action.things_uuid = ""
        return [action]
