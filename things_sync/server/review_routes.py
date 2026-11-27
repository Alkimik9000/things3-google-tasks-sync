"""Routes for the review queue."""

from __future__ import annotations

from typing import Any, Dict, List

from flask import Blueprint, jsonify, request

from things_sync.inbound.review_resolver import CHOICE_LABELS, REVIEW_CHOICES
from things_sync.server.route_helpers import errorResponse, jsonBody
from things_sync.server.server_context import currentContext

MAX_BATCH: int = 500

review_blueprint: Blueprint = Blueprint("review", __name__)


@review_blueprint.route("/api/review")
def listReview() -> Any:
    status: str = request.args.get("status", "open")
    store: Any = currentContext().services.store
    items: List[Dict[str, Any]] = store.listReviewItems(None if status == "all" else status)
    return jsonify({"items": items, "choices": REVIEW_CHOICES, "choice_labels": CHOICE_LABELS})


@review_blueprint.route("/api/review/resolve", methods=["POST"])
def resolveReview() -> Any:
    body: Dict[str, Any] = jsonBody()
    raw_ids: Any = body.get("ids", [])
    choice: str = str(body.get("choice", ""))
    if not isinstance(raw_ids, list) or not raw_ids or len(raw_ids) > MAX_BATCH:
        return errorResponse(400, "config_invalid", "Select between 1 and " + str(MAX_BATCH) + " items.")
    if choice not in CHOICE_LABELS:
        return errorResponse(400, "config_invalid", "Unknown choice.")
    item_ids: List[int] = [int(item_id) for item_id in raw_ids if str(item_id).isdigit()]
    options: Dict[str, Any] = {"date_target": body.get("date_target", "")}
    result: Dict[str, Any] = currentContext().services.reviewResolver().resolve(item_ids, choice, options)
    return jsonify(result)
