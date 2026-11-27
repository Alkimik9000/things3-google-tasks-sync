"""Sign-in state without Google."""

from __future__ import annotations

from typing import Any, Dict


class FakeGoogleAuth:
    def __init__(self) -> None:
        self.signed_in: bool = True
        self.sign_in_calls: int = 0

    def describeStatus(self) -> Dict[str, Any]:
        return {"signed_in": self.signed_in, "can_refresh": self.signed_in, "has_client_file": True, "expiry": None}

    def signIn(self) -> None:
        self.sign_in_calls += 1
        self.signed_in = True

    def signOut(self) -> None:
        self.signed_in = False
