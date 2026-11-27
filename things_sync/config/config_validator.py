"""Validation of settings before they are saved."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from things_sync.config.sync_config import (
    BUCKETS,
    CAPTURE_DATE_MODES,
    CHECKLIST_MODES,
    COMPLETION_MODES,
    DATE_RULES,
    FILTER_MODES,
    POLICY_CHOICES,
    SyncConfig,
)
from things_sync.utils import minutesOfDay


class ConfigValidator:
    """Check a config and report one message per invalid field."""

    def __init__(self, known_list_ids: Optional[List[str]] = None) -> None:
        self.known_list_ids: Optional[List[str]] = known_list_ids

    def validate(self, config: SyncConfig) -> Dict[str, str]:
        """Return ``{field: message}``; empty when the config is valid."""
        errors: Dict[str, str] = {}
        self.checkBindings(config, errors)
        self.checkPolicy(config, errors)
        self.checkChoices(config, errors)
        self.checkNumbers(config, errors)
        self.checkSchedule(config, errors)
        self.checkPaths(config, errors)
        return errors

    def checkBindings(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        for bucket, list_id in config.list_bindings.items():
            if bucket not in BUCKETS:
                errors["list_bindings"] = "Unknown Things list: " + str(bucket)
            elif list_id and self.known_list_ids is not None and list_id not in self.known_list_ids:
                errors["list_bindings"] = "The Google list bound to " + bucket + " no longer exists."

    def checkPolicy(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        for change_type, choice in config.policy.items():
            allowed: Optional[List[str]] = POLICY_CHOICES.get(change_type)
            if allowed is None:
                errors["policy"] = "Unknown change type: " + str(change_type)
            elif choice not in allowed:
                errors["policy"] = (
                    "'" + str(choice) + "' is not allowed for " + change_type + " (choose " + ", ".join(allowed) + ")."
                )

    def checkChoices(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        choice_rules: Dict[str, List[str]] = {
            "area_filter_mode": FILTER_MODES,
            "project_filter_mode": FILTER_MODES,
            "tag_filter_mode": FILTER_MODES,
            "date_rule": DATE_RULES,
            "completion_on_google": COMPLETION_MODES,
            "capture_date_as": CAPTURE_DATE_MODES,
            "checklist_mode": CHECKLIST_MODES,
        }
        for field_name, allowed in choice_rules.items():
            value: Any = getattr(config, field_name)
            if value not in allowed:
                errors[field_name] = "Choose one of: " + ", ".join(allowed) + "."

    def checkNumbers(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        ranges: Dict[str, List[int]] = {
            "max_removals": [0, 10000],
            "max_removal_percent": [0, 100],
            "min_read_percent": [0, 100],
            "backup_retention": [1, 500],
            "schedule_interval_minutes": [5, 1440],
            "server_port": [1024, 65535],
        }
        for field_name, bounds in ranges.items():
            value: Any = getattr(config, field_name)
            if not isinstance(value, int) or isinstance(value, bool) or value < bounds[0] or value > bounds[1]:
                errors[field_name] = "Enter a whole number from " + str(bounds[0]) + " to " + str(bounds[1]) + "."

    def checkSchedule(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        for field_name in ["quiet_start", "quiet_end"]:
            value: str = getattr(config, field_name)
            if value and minutesOfDay(value) is None:
                errors[field_name] = "Use 24-hour HH:MM, or leave empty."
        if bool(config.quiet_start) != bool(config.quiet_end):
            errors["quiet_end"] = "Set both quiet-hour times, or neither."

    def checkPaths(self, config: SyncConfig, errors: Dict[str, str]) -> None:
        if config.things_db_path and not Path(config.things_db_path).expanduser().exists():
            errors["things_db_path"] = "No file at this path."
        if config.credentials_path and not Path(config.credentials_path).expanduser().exists():
            errors["credentials_path"] = "No file at this path."
