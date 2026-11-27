"""Carries out one planned checklist change: removes, updates, then creates subtasks."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from things_sync.engine.field_mapper import makeItemFooter
from things_sync.sync_error import SyncError


class ChecklistExecutor:
    """A subtask that vanished in the meantime is skipped; the next run puts it back."""

    def __init__(self, google_client: Any) -> None:
        self.google_client: Any = google_client

    def apply(self, parent_id: str, list_id: str, operations: Dict[str, Any]) -> int:
        """Return how many subtasks were written."""
        known: Dict[str, str] = dict(operations.get("existing", {}))
        removals: List[str] = list(operations.get("remove", []))
        updates: List[Dict[str, Any]] = list(operations.get("update", []))
        creations: List[Dict[str, Any]] = list(operations.get("create", []))
        if creations and not parent_id:
            raise SyncError("blocked", "The Google task for this checklist is not known yet; run the sync again.")
        for google_id in removals:
            self.quietly(lambda: self.google_client.deleteTask(list_id, google_id))
        for change in updates:
            self.quietly(lambda: self.update(list_id, change))
        for item in creations:
            known[item["item_uuid"]] = self.create(list_id, parent_id, item, known.get(item.get("after") or ""))
        return len(removals) + len(updates) + len(creations)

    def quietly(self, work: Callable[[], Any]) -> None:
        try:
            work()
        except SyncError as error:
            if error.code != "not_found":
                raise

    def create(self, list_id: str, parent_id: str, item: Dict[str, Any], previous: Optional[str]) -> str:
        content: Dict[str, Any] = {"title": item["title"], "notes": makeItemFooter(item["item_uuid"])}
        created: Any = self.google_client.insertTask(
            list_id, content, parent=parent_id, previous=previous, completed=bool(item.get("done"))
        )
        return str(created.id)

    def update(self, list_id: str, change: Dict[str, Any]) -> None:
        content: Dict[str, Any] = {"title": change["title"]} if "title" in change else {}
        done: Optional[bool] = change.get("done")
        if content or done is False:
            self.google_client.updateContent(list_id, change["google_id"], content, done is False)
        if done:
            self.google_client.completeTask(list_id, change["google_id"])
