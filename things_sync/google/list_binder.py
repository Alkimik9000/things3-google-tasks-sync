"""Binds Things lists to Google lists by name, creating the missing ones on request."""

from __future__ import annotations

from typing import Any, Dict, List

from things_sync.config.sync_config import BUCKETS, BUCKET_LABELS, SyncConfig


class ListBinder:
    """Reuses a Google list whose title equals the Things list name; never renames or deletes."""

    def __init__(self, google_client: Any) -> None:
        self.google_client: Any = google_client

    def propose(self, config: SyncConfig) -> Dict[str, Any]:
        """Return the bindings that title matching would produce, and which lists are missing."""
        existing: List[Dict[str, str]] = self.google_client.listTaskLists()
        by_title: Dict[str, str] = {}
        for task_list in existing:
            by_title.setdefault(task_list["title"].strip().casefold(), task_list["id"])
        known_ids: List[str] = [task_list["id"] for task_list in existing]
        bindings: Dict[str, str] = {}
        missing: List[str] = []
        for bucket in BUCKETS:
            current: str = config.list_bindings.get(bucket, "")
            if current and current in known_ids:
                bindings[bucket] = current
            elif BUCKET_LABELS[bucket].casefold() in by_title:
                bindings[bucket] = by_title[BUCKET_LABELS[bucket].casefold()]
            else:
                missing.append(bucket)
        return {"bindings": bindings, "missing": missing, "lists": existing}

    def bind(self, config: SyncConfig, create_missing: bool) -> Dict[str, Any]:
        """Apply the proposal to ``config`` (the caller saves it)."""
        proposal: Dict[str, Any] = self.propose(config)
        created: List[str] = []
        if create_missing:
            for bucket in proposal["missing"]:
                new_list: Dict[str, str] = self.google_client.createTaskList(BUCKET_LABELS[bucket])
                proposal["bindings"][bucket] = new_list["id"]
                created.append(bucket)
            proposal["missing"] = []
        config.list_bindings = dict(proposal["bindings"])
        proposal["created"] = created
        return proposal
