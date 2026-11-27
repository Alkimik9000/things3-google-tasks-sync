"""Carries out planned actions one at a time and keeps the link table in step."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from things_sync.config.sync_config import SyncConfig
from things_sync.engine.checklist_executor import ChecklistExecutor
from things_sync.engine.sync_action import (
    GOOGLE_CHECKLIST,
    GOOGLE_COMPLETE,
    GOOGLE_CREATE,
    GOOGLE_MOVE,
    GOOGLE_REMOVE,
    GOOGLE_UPDATE,
    LINK_ADOPT,
    LINK_CLOSE,
    REVIEW,
    THINGS_CAPTURE,
    THINGS_COMPLETE,
    THINGS_REOPEN,
    THINGS_UPDATE,
    SyncAction,
)
from things_sync.google.google_task import GoogleTask
from things_sync.store.sync_link import STATE_ACTIVE, SyncLink
from things_sync.sync_error import SyncError

GOOGLE_DATE_NOTE: str = "Date on Google: "


class SyncExecutor:
    """Each handler performs one write and then records what both sides now hold."""

    def __init__(
        self,
        google_client: Any,
        store: Any,
        config: SyncConfig,
        things_writer: Optional[Any] = None,
        title_translator: Optional[Any] = None,
    ) -> None:
        self.google_client: Any = google_client
        self.store: Any = store
        self.config: SyncConfig = config
        self.things_writer: Optional[Any] = things_writer
        self.title_translator: Optional[Any] = title_translator
        self.run_id: int = 0
        self.relocated: Dict[str, Tuple[str, str]] = {}
        self.handlers: Dict[str, Callable[[SyncAction], Dict[str, str]]] = {
            GOOGLE_CREATE: self.createInGoogle,
            GOOGLE_UPDATE: self.updateInGoogle,
            GOOGLE_MOVE: self.moveInGoogle,
            GOOGLE_COMPLETE: self.completeInGoogle,
            GOOGLE_REMOVE: self.removeFromGoogle,
            GOOGLE_CHECKLIST: self.syncChecklist,
            LINK_ADOPT: self.adoptLink,
            LINK_CLOSE: self.closeLink,
            THINGS_COMPLETE: self.completeInThings,
            THINGS_CAPTURE: self.captureToThings,
            THINGS_UPDATE: self.updateInThings,
            THINGS_REOPEN: self.reopenInThings,
            REVIEW: self.recordReview,
        }

    def execute(self, action: SyncAction) -> Dict[str, str]:
        """Run one action; returns ids created along the way (for the journal)."""
        handler: Optional[Callable[[SyncAction], Dict[str, str]]] = self.handlers.get(action.kind)
        if handler is None:
            raise SyncError("blocked", "Unknown action kind: " + action.kind)
        return handler(action)

    # ---- helpers --------------------------------------------------------------

    def locate(self, action: SyncAction) -> Tuple[str, str]:
        """Where the Google task is now, allowing for a move earlier in the same run."""
        if action.things_uuid in self.relocated:
            return self.relocated[action.things_uuid]
        return action.google_id, action.google_list_id

    def requireLink(self, things_uuid: str) -> SyncLink:
        link: Optional[SyncLink] = self.store.getLink(things_uuid)
        if link is None:
            raise SyncError("blocked", "No link is recorded for this to-do; run the sync again.")
        return link

    def requireWriter(self) -> Any:
        if self.things_writer is None:
            raise SyncError("things_write_failed", "Writing to Things is not available in this run.")
        return self.things_writer

    def refreshEcho(self, link: SyncLink, google_task: GoogleTask, field_names: List[str]) -> None:
        """Remember Google's answer only for the fields just written.

        Fields that were not sent keep their old echo, so an edit made on the
        phone to another field is still noticed afterwards.
        """
        answer: Dict[str, Any] = google_task.content()
        if not link.echo:
            link.echo = answer
            return
        for name in field_names:
            link.echo[name] = answer[name]

    def closeIfCurrent(self, things_uuid: str, google_id: str, reason: str) -> None:
        link: Optional[SyncLink] = self.store.getLink(things_uuid) if things_uuid else None
        if link is not None and link.isActive() and link.google_id == google_id:
            self.store.closeLink(things_uuid, reason)

    # ---- Google ---------------------------------------------------------------

    def createInGoogle(self, action: SyncAction) -> Dict[str, str]:
        content: Dict[str, Any] = dict(action.payload["content"])
        created: GoogleTask = self.google_client.insertTask(action.google_list_id, content)
        link: SyncLink = SyncLink(
            things_uuid=action.things_uuid,
            google_id=created.id,
            google_list_id=action.google_list_id,
            sent=content,
            echo=created.content(),
            date_source=action.payload.get("date_source", ""),
        )
        self.store.saveLink(link)
        self.relocated[action.things_uuid] = (created.id, action.google_list_id)
        return {"google_id": created.id}

    def updateInGoogle(self, action: SyncAction) -> Dict[str, str]:
        google_id, list_id = self.locate(action)
        content: Dict[str, Any] = dict(action.payload.get("content", {}))
        updated: GoogleTask = self.google_client.updateContent(
            list_id, google_id, content, bool(action.payload.get("reopen"))
        )
        link: SyncLink = self.requireLink(action.things_uuid)
        link.google_id = google_id
        link.google_list_id = list_id
        link.sent.update(content)
        self.refreshEcho(link, updated, list(content.keys()))
        link.state = STATE_ACTIVE
        link.closed_reason = ""
        if "due" in content:
            link.date_source = action.payload.get("date_source", "")
        self.store.saveLink(link)
        return {"google_id": google_id}

    def moveBetweenLists(self, list_id: str, google_id: str, to_list: str) -> GoogleTask:
        """Use the API's move; if Google refuses it, copy to the new list and delete the old task."""
        try:
            return self.google_client.moveTask(list_id, google_id, to_list)
        except SyncError as error:
            if error.code != "google_rejected":
                raise
        original: GoogleTask = self.google_client.getTask(list_id, google_id)
        copy: GoogleTask = self.google_client.insertTask(to_list, original.content())
        self.google_client.deleteTask(list_id, google_id)
        return copy

    def moveInGoogle(self, action: SyncAction) -> Dict[str, str]:
        google_id, list_id = self.locate(action)
        to_list: str = action.payload["to_list"]
        moved: GoogleTask = self.moveBetweenLists(list_id, google_id, to_list)
        link: SyncLink = self.requireLink(action.things_uuid)
        link.google_id = moved.id
        link.google_list_id = to_list
        self.store.saveLink(link)
        self.relocated[action.things_uuid] = (moved.id, to_list)
        return {"google_id": moved.id}

    def completeInGoogle(self, action: SyncAction) -> Dict[str, str]:
        google_id, list_id = self.locate(action)
        self.google_client.completeTask(list_id, google_id)
        self.closeIfCurrent(action.things_uuid, google_id, "out_complete")
        return {}

    def removeFromGoogle(self, action: SyncAction) -> Dict[str, str]:
        google_id, list_id = self.locate(action)
        try:
            self.google_client.deleteTask(list_id, google_id)
        except SyncError as error:
            if error.code != "not_found":
                raise
        self.closeIfCurrent(action.things_uuid, google_id, str(action.payload.get("why", "removed")))
        return {}

    def syncChecklist(self, action: SyncAction) -> Dict[str, str]:
        """Make the subtasks of a mirrored task equal to the Things checklist."""
        google_id, list_id = self.locate(action)
        ChecklistExecutor(self.google_client).apply(google_id, list_id, action.payload)
        return {"google_id": google_id} if google_id else {}

    # ---- links ----------------------------------------------------------------

    def adoptLink(self, action: SyncAction) -> Dict[str, str]:
        content: Dict[str, Any] = dict(action.payload.get("content", {}))
        link: SyncLink = SyncLink(
            things_uuid=action.things_uuid,
            google_id=action.google_id,
            google_list_id=action.google_list_id,
            sent=dict(content),
            echo=dict(content),
        )
        self.store.saveLink(link)
        return {}

    def closeLink(self, action: SyncAction) -> Dict[str, str]:
        self.store.closeLink(action.things_uuid, str(action.payload.get("why", "closed")))
        return {}

    # ---- Things ---------------------------------------------------------------

    def completeInThings(self, action: SyncAction) -> Dict[str, str]:
        self.requireWriter().completeToDo(action.things_uuid)
        self.closeIfCurrent(action.things_uuid, action.google_id, "in_complete")
        return {}

    def captureFields(self, action: SyncAction) -> Dict[str, Any]:
        """Decide title, notes and dates for a to-do captured from Google."""
        title: str = action.payload["title"]
        notes: str = action.payload.get("notes", "")
        due: Optional[str] = action.payload.get("due")
        fields: Dict[str, Any] = {"title": title, "notes": notes, "deadline": None, "when": None}
        if self.title_translator is not None and self.config.translate_captured_titles:
            fields["title"] = self.title_translator.translateOrKeep(title)
            self.reportKeptTitle(self.title_translator.last_error)
        if due and self.config.capture_date_as in ["deadline", "when"]:
            fields[self.config.capture_date_as] = due
        elif due:
            fields["notes"] = (notes + "\n\n" if notes else "") + GOOGLE_DATE_NOTE + due
        return fields

    def reportKeptTitle(self, problem: str) -> None:
        """A rewrite that did not happen is said in the log; the capture itself still goes ahead."""
        if problem:
            self.store.addEvent("warning", "Title kept as typed on Google. " + problem, self.run_id)

    def captureToThings(self, action: SyncAction) -> Dict[str, str]:
        writer: Any = self.requireWriter()
        fields: Dict[str, Any] = self.captureFields(action)
        things_uuid: str = writer.createInboxToDo(fields["title"], fields["notes"], fields["deadline"], fields["when"])
        google_content: Dict[str, Any] = dict(action.payload.get("google_content", {}))
        link: SyncLink = SyncLink(
            things_uuid=things_uuid,
            google_id=action.google_id,
            google_list_id=action.google_list_id,
            sent={},
            echo=google_content,
        )
        self.store.saveLink(link)
        return {"things_uuid": things_uuid}

    def updateInThings(self, action: SyncAction) -> Dict[str, str]:
        fields: Dict[str, Any] = dict(action.payload["fields"])
        google_values: Dict[str, Any] = dict(action.payload.get("google_values", {}))
        self.requireWriter().updateToDo(action.things_uuid, fields)
        link: SyncLink = self.requireLink(action.things_uuid)
        link.echo.update(google_values)
        if "title" in fields and fields["title"] == google_values.get("title"):
            # Things now holds exactly Google's title, so there is nothing to send back.
            link.sent["title"] = fields["title"]
        self.store.saveLink(link)
        return {}

    def reopenInThings(self, action: SyncAction) -> Dict[str, str]:
        self.requireWriter().reopenToDo(action.things_uuid)
        link: SyncLink = self.requireLink(action.things_uuid)
        link.state = STATE_ACTIVE
        link.closed_reason = ""
        self.store.saveLink(link)
        return {}

    # ---- review ---------------------------------------------------------------

    def recordReview(self, action: SyncAction) -> Dict[str, str]:
        self.store.addReviewItem(action, self.run_id)
        return {}
