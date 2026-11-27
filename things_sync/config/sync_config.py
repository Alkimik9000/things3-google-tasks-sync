"""The user-adjustable settings of the syncer."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List

from things_sync.utils import hashJson

BUCKETS: List[str] = ["inbox", "today", "upcoming", "anytime", "someday"]
BUCKET_LABELS: Dict[str, str] = {
    "inbox": "Inbox",
    "today": "Today",
    "upcoming": "Upcoming",
    "anytime": "Anytime",
    "someday": "Someday",
}

# Allowed choices per change type. "auto" applies the change, "queue" sends it
# to the review queue, "ignore" discards it (for phone changes: Things wins).
POLICY_CHOICES: Dict[str, List[str]] = {
    "out_create": ["auto", "ignore"],
    "out_update": ["auto", "ignore"],
    "out_move": ["auto", "ignore"],
    "out_complete": ["auto", "ignore"],
    "out_remove": ["auto", "ignore"],
    "in_complete": ["auto", "queue", "ignore"],
    "in_capture": ["auto", "queue", "ignore"],
    "in_edit_title": ["auto", "queue", "ignore"],
    "in_edit_notes": ["auto", "queue", "ignore"],
    "in_edit_date": ["auto", "queue", "ignore"],
    "in_reopen": ["queue", "ignore"],
    "in_delete": ["queue", "ignore"],
    "conflict": ["queue", "ignore"],
}
POLICY_DEFAULTS: Dict[str, str] = {
    "out_create": "auto",
    "out_update": "auto",
    "out_move": "auto",
    "out_complete": "auto",
    "out_remove": "auto",
    "in_complete": "auto",
    "in_capture": "auto",
    "in_edit_title": "queue",
    "in_edit_notes": "queue",
    "in_edit_date": "queue",
    "in_reopen": "queue",
    "in_delete": "queue",
    "conflict": "queue",
}
FILTER_MODES: List[str] = ["all", "include", "exclude"]
DATE_RULES: List[str] = ["deadline_else_when", "deadline_only", "when_only", "none"]
COMPLETION_MODES: List[str] = ["complete", "remove"]
CAPTURE_DATE_MODES: List[str] = ["note", "deadline", "when"]
CHECKLIST_MODES: List[str] = ["notes", "subtasks", "off"]
OPERATIONAL_FIELDS: List[str] = [
    "schedule_enabled",
    "schedule_interval_minutes",
    "quiet_start",
    "quiet_end",
    "server_port",
    "backup_retention",
    "dry_run_default",
    "notify_on_attention",
]


@dataclass
class SyncConfig:
    """All settings, flat so they map directly to the settings form."""

    list_bindings: Dict[str, str] = field(default_factory=dict)
    policy: Dict[str, str] = field(default_factory=lambda: dict(POLICY_DEFAULTS))
    area_filter_mode: str = "all"
    area_filter_uuids: List[str] = field(default_factory=list)
    project_filter_mode: str = "all"
    project_filter_uuids: List[str] = field(default_factory=list)
    tag_filter_mode: str = "all"
    tag_filter_titles: List[str] = field(default_factory=list)
    date_rule: str = "deadline_else_when"
    notes_context: bool = True
    checklist_mode: str = "notes"
    completion_on_google: str = "complete"
    capture_date_as: str = "note"
    translate_captured_titles: bool = False
    dry_run_default: bool = True
    max_removals: int = 10
    max_removal_percent: int = 20
    min_read_percent: int = 50
    backup_retention: int = 20
    schedule_enabled: bool = False
    schedule_interval_minutes: int = 15
    quiet_start: str = ""
    quiet_end: str = ""
    notify_on_attention: bool = True
    things_db_path: str = ""
    credentials_path: str = ""
    server_port: int = 8765

    def toDict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable copy."""
        return asdict(self)

    def boundListIds(self) -> List[str]:
        """Return the distinct Google list ids that buckets are bound to."""
        list_ids: List[str] = []
        for bucket in BUCKETS:
            list_id: str = self.list_bindings.get(bucket, "")
            if list_id and list_id not in list_ids:
                list_ids.append(list_id)
        return list_ids

    def policyFor(self, change_type: str) -> str:
        """Return the configured disposition for one change type."""
        return self.policy.get(change_type, POLICY_DEFAULTS.get(change_type, "queue"))

    def syncHash(self) -> str:
        """Hash of every setting that changes what a sync does."""
        relevant: Dict[str, Any] = {
            key: value for key, value in self.toDict().items() if key not in OPERATIONAL_FIELDS
        }
        return hashJson(relevant)


def configFromDict(raw: Dict[str, Any]) -> SyncConfig:
    """Build a config from stored JSON, ignoring unknown keys and filling defaults."""
    known_names: List[str] = [item.name for item in fields(SyncConfig)]
    values: Dict[str, Any] = {key: value for key, value in raw.items() if key in known_names}
    config: SyncConfig = SyncConfig(**values)
    merged_policy: Dict[str, str] = dict(POLICY_DEFAULTS)
    merged_policy.update({key: value for key, value in config.policy.items() if key in POLICY_DEFAULTS})
    config.policy = merged_policy
    return config
