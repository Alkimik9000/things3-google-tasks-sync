"""Routes for status, starting and cancelling syncs, history, logs and the live stream."""

from __future__ import annotations

import json
import time
from typing import Any, Dict, Iterator, List, Optional

from flask import Blueprint, Response, jsonify, request, stream_with_context

from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.server.route_helpers import errorResponse, intArgument, jsonBody
from things_sync.server.server_context import ServerContext, currentContext
from things_sync.server.status_builder import buildStatus

STREAM_POLL_SECONDS: float = 0.4
STREAM_MAX_SECONDS: float = 600.0
KEEP_ALIVE_EVERY: int = 30

run_blueprint: Blueprint = Blueprint("runs", __name__)


@run_blueprint.route("/api/ping")
def ping() -> Any:
    return jsonify({"app": "things-sync"})


@run_blueprint.route("/api/status")
def getStatus() -> Any:
    return jsonify(buildStatus(currentContext()))


@run_blueprint.route("/api/runs", methods=["POST"])
def startRun() -> Any:
    body: Dict[str, Any] = jsonBody()
    mode: str = str(body.get("mode", MODE_DRY_RUN))
    if mode not in [MODE_DRY_RUN, MODE_APPLY]:
        return errorResponse(400, "config_invalid", "Unknown mode.")
    confirmed: List[str] = [str(code) for code in body.get("confirmed_blocks", [])]
    run_request: RunRequest = RunRequest(
        mode=mode,
        trigger="manual",
        confirmed_blocks=confirmed,
        expected_fingerprint=str(body.get("expected_fingerprint", "")),
    )
    currentContext().run_manager.start(run_request)
    return jsonify({"started": True}), 202


@run_blueprint.route("/api/runs/cancel", methods=["POST"])
def cancelRun() -> Any:
    return jsonify({"cancelling": currentContext().run_manager.cancel()})


@run_blueprint.route("/api/runs")
def listRuns() -> Any:
    store: Any = currentContext().services.store
    runs: List[Dict[str, Any]] = store.listRuns(intArgument("limit", 50, 1, 200), intArgument("offset", 0))
    return jsonify({"runs": runs})


@run_blueprint.route("/api/runs/<int:run_id>")
def getRun(run_id: int) -> Any:
    store: Any = currentContext().services.store
    run: Optional[Dict[str, Any]] = store.getRun(run_id)
    if run is None:
        return errorResponse(404, "not_found", "No such run.")
    return jsonify({"run": run, "actions": store.listActions(run_id)})


@run_blueprint.route("/api/events")
def listEvents() -> Any:
    store: Any = currentContext().services.store
    events: List[Dict[str, Any]] = store.listEvents(
        after_id=intArgument("after", 0),
        limit=intArgument("limit", 300, 1, 2000),
        level=request.args.get("level", ""),
        search=request.args.get("search", ""),
        run_id=intArgument("run_id", 0),
        newest_first=request.args.get("newest") == "1",
    )
    return jsonify({"events": events})


def formatStreamEvent(event: Dict[str, Any]) -> str:
    return "id: " + str(event["id"]) + "\ndata: " + json.dumps(event, ensure_ascii=False) + "\n\n"


def streamEvents(context: ServerContext, after_id: int, max_seconds: float) -> Iterator[str]:
    """Yield new log events as server-sent events until the time limit; the browser reconnects."""
    store: Any = context.services.store
    cursor: int = after_id
    started: float = time.time()
    idle_polls: int = 0
    yield ": connected\n\n"
    while time.time() - started < max_seconds:
        events: List[Dict[str, Any]] = store.listEvents(after_id=cursor, limit=200)
        for event in events:
            cursor = event["id"]
            yield formatStreamEvent(event)
        idle_polls = 0 if events else idle_polls + 1
        if idle_polls and idle_polls % KEEP_ALIVE_EVERY == 0:
            yield ": keep-alive\n\n"
        time.sleep(STREAM_POLL_SECONDS)


@run_blueprint.route("/api/events/stream")
def openEventStream() -> Any:
    context: ServerContext = currentContext()
    last_seen: str = request.headers.get("Last-Event-ID", "") or request.args.get("after", "0")
    after_id: int = int(last_seen) if last_seen.isdigit() else 0
    max_seconds: float = float(intArgument("max_seconds", int(STREAM_MAX_SECONDS), 0, int(STREAM_MAX_SECONDS)))
    headers: Dict[str, str] = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    generator: Iterator[str] = streamEvents(context, after_id, max_seconds)
    return Response(stream_with_context(generator), mimetype="text/event-stream", headers=headers)


@run_blueprint.route("/api/tasks/timeline")
def getTimeline() -> Any:
    store: Any = currentContext().services.store
    actions: List[Dict[str, Any]] = store.taskTimeline(
        things_uuid=request.args.get("things_uuid", ""), google_id=request.args.get("google_id", "")
    )
    return jsonify({"actions": actions})
