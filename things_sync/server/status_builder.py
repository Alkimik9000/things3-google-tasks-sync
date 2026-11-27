"""Builds the dashboard status without touching the network or the Things app."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from things_sync.config.sync_config import BUCKET_LABELS, BUCKETS, SyncConfig
from things_sync.server.server_context import ServerContext
from things_sync.sync_error import SyncError

APP_VERSION: str = "2.0.0"


def thingsAvailable(services: Any) -> bool:
    try:
        services.snapshotReader().locateDatabase()
    except SyncError:
        return False
    return True


def currentRunStatus(context: ServerContext) -> Optional[Dict[str, Any]]:
    """The run in progress in any process, with its live progress; None when idle."""
    store: Any = context.services.store
    current: Optional[Dict[str, Any]] = store.currentRun()
    if current is None:
        return None
    if not context.run_manager.isRunning() and not context.services.isRunLockHeld():
        return None
    current["progress"] = store.runProgress(current["id"])
    return current


def nextStep(config: SyncConfig, google: Dict[str, Any], things_found: bool, last_apply: Optional[Dict[str, Any]]) -> str:
    """Name the single most useful thing to do next, for the dashboard's call to action."""
    if not things_found:
        return "things_missing"
    if not google["has_client_file"]:
        return "client_file_missing"
    if not google["signed_in"]:
        return "sign_in"
    if not config.boundListIds():
        return "bind_lists"
    if last_apply is None:
        return "first_sync"
    return "ready"


def buildStatus(context: ServerContext) -> Dict[str, Any]:
    services: Any = context.services
    store: Any = services.store
    config: SyncConfig = services.config()
    google: Dict[str, Any] = services.googleAuth().describeStatus()
    things_found: bool = thingsAvailable(services)
    last_apply: Optional[Dict[str, Any]] = store.lastRun("apply")
    unbound: List[str] = [BUCKET_LABELS[bucket] for bucket in BUCKETS if not config.list_bindings.get(bucket)]
    approved: Optional[str] = store.getMeta("approved_config_hash")
    return {
        "version": APP_VERSION,
        "current_run": currentRunStatus(context),
        "jobs": context.run_manager.describe(),
        "last_run": store.lastRun(),
        "last_apply": last_apply,
        "last_preview": store.lastRun("dry_run"),
        "google": google,
        "things_found": things_found,
        "links_active": store.countLinks(),
        "open_reviews": store.countOpenReviews(),
        "unbound_lists": unbound,
        "bindings": config.list_bindings,
        "dry_run_default": config.dry_run_default,
        "settings_need_manual_sync": bool(config.boundListIds()) and approved != config.syncHash(),
        "schedule": {
            "enabled": config.schedule_enabled,
            "interval_minutes": config.schedule_interval_minutes,
            "agent": context.scheduleStatus(),
        },
        "next_step": nextStep(config, google, things_found, last_apply),
        "last_event_id": store.lastEventId(),
    }
