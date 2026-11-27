"""A stand-in for the snapshot reader where only the Things URL token matters."""

from __future__ import annotations

from typing import Optional


class FakeTokenReader:
    """Returns a fixed Things URL token, or none when Things URLs are switched off."""

    def __init__(self, token: Optional[str] = "url-token-123") -> None:
        self.token: Optional[str] = token

    def readAuthToken(self) -> Optional[str]:
        return self.token
