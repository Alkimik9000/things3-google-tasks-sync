"""Secret storage in the macOS login Keychain."""

from __future__ import annotations

from typing import Optional

import keyring
from keyring.errors import KeyringError, PasswordDeleteError


class KeychainStore:
    """Read and write secrets under one Keychain service name."""

    def __init__(self, service_name: str = "Things3GoogleSync") -> None:
        self.service_name: str = service_name

    def read(self, key: str) -> Optional[str]:
        """Return the stored secret, or None when absent or unreadable."""
        try:
            return keyring.get_password(self.service_name, key)
        except KeyringError:
            return None

    def write(self, key: str, value: str) -> None:
        """Store ``value`` under ``key``, replacing any previous value."""
        keyring.set_password(self.service_name, key, value)

    def delete(self, key: str) -> None:
        """Remove ``key`` if present."""
        try:
            keyring.delete_password(self.service_name, key)
        except (PasswordDeleteError, KeyringError):
            return
