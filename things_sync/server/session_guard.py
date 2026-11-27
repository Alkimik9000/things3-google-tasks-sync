"""Keeps the control center private to this Mac and this user."""

from __future__ import annotations

import hmac
import secrets
from pathlib import Path
from typing import Any, List, Optional, Tuple

from things_sync.utils import appFile, writeTextPrivate

COOKIE_NAME: str = "things_sync_session"
COOKIE_MAX_AGE: int = 30 * 24 * 3600
SAFE_METHODS: List[str] = ["GET", "HEAD", "OPTIONS"]


class SessionGuard:
    """Three checks on every request: the Host header, the Origin of writes, and a secret token.

    The Host check defeats DNS rebinding, the Origin and JSON checks defeat
    cross-site requests from other pages, and the token keeps out other local
    users and programs.
    """

    def __init__(self, token_path: Optional[Path] = None) -> None:
        self.token_path: Path = token_path or appFile("session_token")
        self.port: int = 0
        self.token: str = self.loadOrCreateToken()

    def loadOrCreateToken(self) -> str:
        if self.token_path.exists():
            stored: str = self.token_path.read_text(encoding="utf-8").strip()
            if len(stored) >= 32:
                return stored
        token: str = secrets.token_urlsafe(32)
        writeTextPrivate(self.token_path, token)
        return token

    def allowedHosts(self) -> List[str]:
        return ["127.0.0.1:" + str(self.port), "localhost:" + str(self.port)]

    def hostAllowed(self, host: Optional[str]) -> bool:
        return bool(host) and host in self.allowedHosts()

    def originAllowed(self, origin: Optional[str]) -> bool:
        """Browsers always send Origin on cross-site writes; no Origin means a non-browser client."""
        if not origin:
            return True
        return origin in ["http://" + host for host in self.allowedHosts()]

    def tokenMatches(self, candidate: Optional[str]) -> bool:
        return bool(candidate) and hmac.compare_digest(str(candidate), self.token)

    def presentedToken(self, flask_request: Any) -> Optional[str]:
        header: str = flask_request.headers.get("Authorization", "")
        if header.startswith("Bearer "):
            return header[len("Bearer "):]
        return flask_request.cookies.get(COOKIE_NAME)

    def check(self, flask_request: Any) -> Optional[Tuple[int, str, str]]:
        """Return None when the request may proceed, else ``(status, code, message)``."""
        if not self.hostAllowed(flask_request.host):
            return 403, "forbidden_host", "This address is not allowed."
        if flask_request.method not in SAFE_METHODS:
            if not self.originAllowed(flask_request.headers.get("Origin")):
                return 403, "forbidden_origin", "Requests from other sites are not allowed."
            if flask_request.mimetype != "application/json":
                return 415, "json_required", "Send JSON."
        if self.tokenMatches(self.presentedToken(flask_request)):
            return None
        if flask_request.path == "/" and self.tokenMatches(flask_request.args.get("token")):
            return None
        return 401, "unauthorized", "Open Things Sync from the Dock, or run: python -m things_sync serve"

    def entryUrl(self) -> str:
        """The link that signs the browser in; it is exchanged for a cookie on first use."""
        return "http://127.0.0.1:" + str(self.port) + "/?token=" + self.token
