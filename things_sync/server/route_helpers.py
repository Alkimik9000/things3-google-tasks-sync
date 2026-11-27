"""Small helpers shared by the route modules."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from flask import jsonify, request

from things_sync.sync_error import SyncError

ERROR_STATUS: Dict[str, int] = {
    "config_invalid": 400,
    "not_found": 404,
    "locked": 409,
    "blocked": 409,
    "plan_changed": 409,
    "cancelled": 409,
    "reauth_required": 502,
    "google_api": 502,
    "google_rejected": 502,
    "google_conflict": 502,
    "things_unavailable": 503,
    "things_write_failed": 503,
}


def errorResponse(status: int, code: str, message: str, extra: Any = None) -> Tuple[Any, int]:
    """Every error has the same JSON shape so the UI can always show a message."""
    body: Dict[str, Any] = {"error": {"code": code, "message": message}}
    if extra is not None:
        body["error"]["fields"] = extra
    return jsonify(body), status


def syncErrorResponse(error: SyncError) -> Tuple[Any, int]:
    return errorResponse(ERROR_STATUS.get(error.code, 500), error.code, error.message)


def jsonBody() -> Dict[str, Any]:
    """Return the request's JSON object, or an empty dict."""
    body: Any = request.get_json(silent=True)
    return body if isinstance(body, dict) else {}


def intArgument(name: str, default: int, minimum: int = 0, maximum: int = 100000) -> int:
    """Read a bounded integer query parameter."""
    try:
        value: int = int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))
