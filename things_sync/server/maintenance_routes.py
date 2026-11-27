"""Routes for diagnostics, state backups and log export."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

from flask import Blueprint, Response, jsonify

from things_sync.diagnostics.doctor import Doctor
from things_sync.engine.run_lock import RunLock
from things_sync.server.app_paths import describePaths, folderPaths
from things_sync.server.route_helpers import errorResponse, jsonBody
from things_sync.server.server_context import ServerContext, currentContext
from things_sync.store.sync_link import STATE_EXCLUDED
from things_sync.utils import appFile, nowIso, redactSecrets

RESET_WORD: str = "RESET"
EXPORT_EVENT_LIMIT: int = 5000

maintenance_blueprint: Blueprint = Blueprint("maintenance", __name__)


@maintenance_blueprint.route("/api/diagnostics")
def getDiagnostics() -> Any:
    stored: Dict[str, Any] = currentContext().services.store.getMeta("doctor_results", {"at": "", "results": []})
    return jsonify(stored)


@maintenance_blueprint.route("/api/diagnostics/run", methods=["POST"])
def runDiagnostics() -> Any:
    context: ServerContext = currentContext()
    results: List[Dict[str, Any]] = Doctor(context.services, context.launch_agent).runAll()
    return jsonify({"at": nowIso(), "results": results})


@maintenance_blueprint.route("/api/state/backups")
def listBackups() -> Any:
    store: Any = currentContext().services.store
    excluded: int = len(store.listLinks(STATE_EXCLUDED))
    return jsonify({"backups": store.listBackups(), "excluded_links": excluded})


@maintenance_blueprint.route("/api/state/backup", methods=["POST"])
def makeBackup() -> Any:
    store: Any = currentContext().services.store
    name: str = store.backup(label="manual").name
    return jsonify({"name": name, "backups": store.listBackups()})


@maintenance_blueprint.route("/api/state/restore", methods=["POST"])
def restoreBackup() -> Any:
    store: Any = currentContext().services.store
    name: str = str(jsonBody().get("name", ""))
    with RunLock(appFile("run.lock")):
        store.restore(name)
    store.addEvent("warning", "Sync state restored from " + name + ".")
    return jsonify({"restored": name})


@maintenance_blueprint.route("/api/state/reset", methods=["POST"])
def resetState() -> Any:
    if jsonBody().get("confirm") != RESET_WORD:
        return errorResponse(400, "config_invalid", "Type " + RESET_WORD + " to confirm.")
    store: Any = currentContext().services.store
    with RunLock(appFile("run.lock")):
        backup_name: str = store.resetSyncState().name
    store.addEvent("warning", "Sync state was reset. A backup was kept as " + backup_name + ".")
    return jsonify({"backup": backup_name})


@maintenance_blueprint.route("/api/state/resume-excluded", methods=["POST"])
def resumeExcluded() -> Any:
    """Undo every 'Stop syncing this to-do' decision."""
    store: Any = currentContext().services.store
    resumed: int = 0
    for link in store.listLinks(STATE_EXCLUDED):
        store.closeLink(link.things_uuid, "resumed")
        resumed += 1
    return jsonify({"resumed": resumed})


@maintenance_blueprint.route("/api/paths")
def getPaths() -> Any:
    return jsonify(describePaths(currentContext().services))


@maintenance_blueprint.route("/api/folders/open", methods=["POST"])
def openFolder() -> Any:
    """Show one of the app's own folders in Finder. The caller names it; it never sends a path."""
    context: ServerContext = currentContext()
    folders: Dict[str, Path] = folderPaths(context.services)
    name: str = str(jsonBody().get("folder", ""))
    if name not in folders:
        return errorResponse(400, "config_invalid", "Unknown folder.")
    if not context.folder_opener(folders[name]):
        return errorResponse(500, "open_failed", "macOS could not open " + str(folders[name]) + ".")
    return jsonify({"opened": name, "path": str(folders[name])})


def buildExport(context: ServerContext) -> str:
    """A plain-text bundle for troubleshooting; secrets are masked, task titles are included."""
    store: Any = context.services.store
    lines: List[str] = ["Things <-> Google Tasks sync: diagnostic export", "created: " + nowIso(), ""]
    lines.append("== settings ==")
    lines.append(json.dumps(context.services.config().toDict(), indent=2, ensure_ascii=False, sort_keys=True))
    lines.append("")
    lines.append("== last checks ==")
    for result in store.getMeta("doctor_results", {"results": []})["results"]:
        lines.append("[" + result["status"] + "] " + result["title"] + ": " + result["detail"])
    lines.append("")
    lines.append("== recent runs ==")
    for run in store.listRuns(30):
        lines.append(
            "#" + str(run["id"]) + " " + run["started_at"] + " " + run["mode"] + " " + run["trigger"] + " " + run["status"]
            + " " + run["error"]
        )
    lines.append("")
    lines.append("== log ==")
    for event in reversed(store.listEvents(limit=EXPORT_EVENT_LIMIT, newest_first=True)):
        if event["level"] != "progress":
            lines.append(event["at"] + " [" + event["level"] + "] run " + str(event["run_id"]) + ": " + event["message"])
    return redactSecrets("\n".join(lines)) + "\n"


@maintenance_blueprint.route("/api/logs/export")
def exportLogs() -> Any:
    headers: Dict[str, str] = {"Content-Disposition": "attachment; filename=things-sync-diagnostics.txt"}
    return Response(buildExport(currentContext()), mimetype="text/plain; charset=utf-8", headers=headers)
