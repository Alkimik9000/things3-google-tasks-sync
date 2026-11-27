"""The single exception type raised by the sync package."""

from __future__ import annotations


class SyncError(Exception):
    """An actionable failure, identified by a short machine-readable code.

    Codes in use: ``reauth_required``, ``google_api``, ``google_rejected``, ``google_conflict``,
    ``things_unavailable``, ``things_write_failed``, ``locked``, ``blocked``,
    ``plan_changed``, ``cancelled``, ``config_invalid``, ``not_found``.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code: str = code
        self.message: str = message

    def describe(self) -> str:
        """Return ``code: message`` for logs and run records."""
        return self.code + ": " + self.message
