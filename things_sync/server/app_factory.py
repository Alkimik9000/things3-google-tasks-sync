"""Assembles the Flask application of the control center."""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any, Optional, Tuple

from flask import Flask, Response, redirect, request, send_from_directory

from things_sync.server.maintenance_routes import maintenance_blueprint
from things_sync.server.review_routes import review_blueprint
from things_sync.server.route_helpers import errorResponse, syncErrorResponse
from things_sync.server.run_routes import run_blueprint
from things_sync.server.server_context import CONTEXT_KEY, ServerContext, currentContext
from things_sync.server.session_guard import COOKIE_MAX_AGE, COOKIE_NAME
from things_sync.server.settings_routes import settings_blueprint
from things_sync.sync_error import SyncError
from things_sync.utils import repoRoot

CONTENT_SECURITY_POLICY: str = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)
NOT_BUILT_PAGE: str = (
    "<!doctype html><meta charset='utf-8'><title>Things Sync</title>"
    "<body style='font-family:-apple-system,sans-serif;margin:3rem'>"
    "<h1>The control center has not been built yet</h1>"
    "<p>Run <code>npm install &amp;&amp; npm run build</code> inside the <code>web</code> folder, then reload.</p>"
)
SIGNED_OUT_PAGE: str = (
    "<!doctype html><meta charset='utf-8'><title>Things Sync</title>"
    "<body style='font-family:-apple-system,sans-serif;margin:3rem'>"
    "<h1>Open the control center from its own link</h1>"
    "<p>Use the menu-bar item, or run <code>python -m things_sync serve</code>. "
    "That opens a private link for this browser.</p>"
)


def webRoot() -> Path:
    return repoRoot() / "web" / "dist"


def guardRequest() -> Optional[Any]:
    """Runs before every request; see ``SessionGuard`` for the rules."""
    refusal: Optional[Tuple[int, str, str]] = currentContext().guard.check(request)
    if refusal is None:
        return None
    status, code, message = refusal
    if status == 401 and not request.path.startswith("/api/"):
        return Response(SIGNED_OUT_PAGE, status=401, mimetype="text/html")
    return errorResponse(status, code, message)


def addSecurityHeaders(response: Any) -> Any:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    if request.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def handleSyncError(error: SyncError) -> Any:
    return syncErrorResponse(error)


def handleUnexpectedError(error: Exception) -> Any:
    code: int = getattr(error, "code", 500)
    if isinstance(code, int) and 400 <= code < 500:
        return errorResponse(code, "http_" + str(code), getattr(error, "description", "Request failed."))
    currentContext().services.store.addEvent(
        "error", "Control center error (" + type(error).__name__ + ")", 0, {"trace": traceback.format_exc()[-3000:]}
    )
    return errorResponse(500, "internal", "Something went wrong in the control center. Details are in Logs.")


def serveIndex() -> Any:
    """Exchange the one-time link for a cookie, then serve the app."""
    guard: Any = currentContext().guard
    if guard.tokenMatches(request.args.get("token")):
        response: Any = redirect("/")
        response.set_cookie(COOKIE_NAME, guard.token, max_age=COOKIE_MAX_AGE, httponly=True, samesite="Strict")
        return response
    if not (webRoot() / "index.html").exists():
        return Response(NOT_BUILT_PAGE, mimetype="text/html")
    return send_from_directory(str(webRoot()), "index.html")


def serveAsset(asset_path: str) -> Any:
    if asset_path.startswith("api/"):
        return errorResponse(404, "not_found", "No such endpoint.")
    return send_from_directory(str(webRoot()), asset_path)


def createApp(context: ServerContext) -> Flask:
    app: Flask = Flask("things_sync_control_center", static_folder=None)
    app.config[CONTEXT_KEY] = context
    app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
    app.before_request(guardRequest)
    app.after_request(addSecurityHeaders)
    app.register_error_handler(SyncError, handleSyncError)
    app.register_error_handler(Exception, handleUnexpectedError)
    for blueprint in [run_blueprint, settings_blueprint, review_blueprint, maintenance_blueprint]:
        app.register_blueprint(blueprint)
    app.add_url_rule("/", "index", serveIndex)
    app.add_url_rule("/<path:asset_path>", "asset", serveAsset)
    return app
