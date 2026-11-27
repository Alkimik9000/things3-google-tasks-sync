"""Routes for settings, Google account and lists, and the Things structure used by filters."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify

from things_sync.config.config_validator import ConfigValidator
from things_sync.config.sync_config import (
    BUCKET_LABELS,
    BUCKETS,
    CAPTURE_DATE_MODES,
    CHECKLIST_MODES,
    COMPLETION_MODES,
    DATE_RULES,
    FILTER_MODES,
    POLICY_CHOICES,
    POLICY_DEFAULTS,
    SyncConfig,
    configFromDict,
)
from things_sync.google.list_binder import ListBinder
from things_sync.server.route_helpers import errorResponse, jsonBody
from things_sync.server.server_context import ServerContext, currentContext
from things_sync.sync_error import SyncError

settings_blueprint: Blueprint = Blueprint("settings", __name__)


def configOptions() -> Dict[str, Any]:
    return {
        "buckets": BUCKETS,
        "bucket_labels": BUCKET_LABELS,
        "policy_choices": POLICY_CHOICES,
        "policy_defaults": POLICY_DEFAULTS,
        "date_rules": DATE_RULES,
        "filter_modes": FILTER_MODES,
        "completion_modes": COMPLETION_MODES,
        "capture_date_modes": CAPTURE_DATE_MODES,
        "checklist_modes": CHECKLIST_MODES,
    }


def configPayload(context: ServerContext, config: SyncConfig) -> Dict[str, Any]:
    return {
        "config": config.toDict(),
        "options": configOptions(),
        "translator_configured": context.services.titleTranslator().isConfigured(),
        "warnings": configWarnings(config),
    }


def configWarnings(config: SyncConfig) -> List[str]:
    """Consequences worth knowing before saving; none of them block saving."""
    warnings: List[str] = []
    if config.policyFor("in_capture") != "ignore" and not config.list_bindings.get("inbox"):
        warnings.append(
            "Inbox is not bound to a Google list: a task captured from the phone will leave Google once it is in the Things Inbox."
        )
    if config.translate_captured_titles and config.policyFor("in_capture") == "ignore":
        warnings.append("Title rewriting is on, but capturing new Google tasks is switched off.")
    return warnings


def proposedConfig(context: ServerContext) -> SyncConfig:
    """Merge the submitted values over the saved settings."""
    merged: Dict[str, Any] = context.services.config().toDict()
    merged.update(jsonBody().get("config", {}))
    return configFromDict(merged)


def knownListIds(context: ServerContext, config: SyncConfig) -> Optional[List[str]]:
    """Fetch Google's list ids only when bindings changed; None means 'could not check'."""
    if config.list_bindings == context.services.config().list_bindings:
        return None
    try:
        return [task_list["id"] for task_list in context.services.googleClient().listTaskLists()]
    except SyncError:
        return None


def syncScheduleAgent(context: ServerContext, before: SyncConfig, after: SyncConfig) -> None:
    """Keep the launchd agent in step with the saved schedule settings."""
    unchanged: bool = (
        before.schedule_enabled == after.schedule_enabled
        and before.schedule_interval_minutes == after.schedule_interval_minutes
    )
    if unchanged:
        return
    if after.schedule_enabled:
        context.launch_agent.install(after.schedule_interval_minutes)
    else:
        context.launch_agent.uninstall()
    context.scheduleStatus(fresh=True)


@settings_blueprint.route("/api/config")
def getConfig() -> Any:
    context: ServerContext = currentContext()
    return jsonify(configPayload(context, context.services.config()))


@settings_blueprint.route("/api/config", methods=["PUT"])
def saveConfig() -> Any:
    context: ServerContext = currentContext()
    before: SyncConfig = context.services.config()
    config: SyncConfig = proposedConfig(context)
    errors: Dict[str, str] = ConfigValidator(knownListIds(context, config)).validate(config)
    if errors:
        return errorResponse(400, "config_invalid", "Some settings need attention.", errors)
    syncScheduleAgent(context, before, config)
    context.services.config_store.save(config)
    context.services.store.addEvent("info", "Settings saved.")
    return jsonify(configPayload(context, config))


@settings_blueprint.route("/api/config/preview", methods=["POST"])
def previewConfig() -> Any:
    context: ServerContext = currentContext()
    config: SyncConfig = proposedConfig(context)
    errors: Dict[str, str] = ConfigValidator().validate(config)
    if errors:
        return errorResponse(400, "config_invalid", "Some settings need attention.", errors)
    summary: Dict[str, Any] = context.services.runner().previewSettings(config)
    samples: List[Dict[str, Any]] = summary.pop("samples", [])
    return jsonify({"summary": summary, "samples": samples, "warnings": configWarnings(config)})


@settings_blueprint.route("/api/google/lists")
def listGoogleLists() -> Any:
    return jsonify({"lists": currentContext().services.googleClient().listTaskLists()})


@settings_blueprint.route("/api/google/lists", methods=["POST"])
def createGoogleList() -> Any:
    title: str = str(jsonBody().get("title", "")).strip()
    if not title or len(title) > 100:
        return errorResponse(400, "config_invalid", "Enter a list name of up to 100 characters.")
    return jsonify({"list": currentContext().services.googleClient().createTaskList(title)})


@settings_blueprint.route("/api/google/bind", methods=["POST"])
def bindByName() -> Any:
    context: ServerContext = currentContext()
    config: SyncConfig = context.services.config()
    result: Dict[str, Any] = ListBinder(context.services.googleClient()).bind(
        config, bool(jsonBody().get("create_missing"))
    )
    context.services.config_store.save(config)
    payload: Dict[str, Any] = configPayload(context, config)
    payload.update({"created": result["created"], "missing": result["missing"], "lists": result["lists"]})
    return jsonify(payload)


@settings_blueprint.route("/api/google/signin", methods=["POST"])
def signIn() -> Any:
    return jsonify({"started": currentContext().run_manager.startSignIn()})


@settings_blueprint.route("/api/google/signout", methods=["POST"])
def signOut() -> Any:
    context: ServerContext = currentContext()
    context.services.googleAuth().signOut()
    context.services.store.addEvent("info", "Signed out of Google.")
    return jsonify({"signed_out": True})


@settings_blueprint.route("/api/things/structure")
def getThingsStructure() -> Any:
    snapshot: Any = currentContext().services.snapshotReader().read()
    return jsonify({"areas": snapshot.areas, "projects": snapshot.projects, "tags": snapshot.tags})


@settings_blueprint.route("/api/translator/key", methods=["PUT"])
def saveTranslatorKey() -> Any:
    context: ServerContext = currentContext()
    context.services.titleTranslator().saveKey(str(jsonBody().get("key", "")).strip())
    return jsonify({"translator_configured": context.services.titleTranslator().isConfigured()})
