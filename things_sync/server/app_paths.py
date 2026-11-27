"""Where the app keeps its files, for the Settings and Diagnostics pages."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from things_sync.sync_error import SyncError
from things_sync.utils import appFile, appSupportDir

FOLDER_LABELS: Dict[str, str] = {
    "data": "Settings and sync state",
    "logs": "Logs",
    "backups": "State backups",
}


def folderPaths(services: Any) -> Dict[str, Path]:
    """The only folders the control center will open; nothing else can be requested."""
    return {
        "data": appSupportDir(),
        "logs": appFile("logs", "schedule.log").parent,
        "backups": services.store.backupsDir(),
    }


def detectedDatabase(services: Any) -> str:
    try:
        return str(services.snapshotReader().locateDatabase())
    except SyncError:
        return ""


def thingsUrlsEnabled(services: Any) -> bool:
    """True when Things has 'Enable Things URLs' switched on. The token itself is never returned."""
    try:
        return bool(services.snapshotReader().readAuthToken())
    except (SyncError, OSError, ValueError):
        return False


def describeFolders(services: Any) -> List[Dict[str, str]]:
    paths: Dict[str, Path] = folderPaths(services)
    return [{"id": name, "label": FOLDER_LABELS[name], "path": str(paths[name])} for name in FOLDER_LABELS]


def describePaths(services: Any) -> Dict[str, Any]:
    """Paths in use right now, including the automatic ones when a setting is left empty."""
    config: Any = services.config()
    credentials_file: Path = services.config_store.credentialsPath(config)
    database: str = detectedDatabase(services)
    return {
        "folders": describeFolders(services),
        "credentials_file": str(credentials_file),
        "credentials_found": credentials_file.exists(),
        "things_database": database,
        "things_urls_enabled": bool(database) and thingsUrlsEnabled(services),
    }
