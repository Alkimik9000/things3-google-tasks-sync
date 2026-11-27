"""An in-memory replacement for the Keychain."""

from __future__ import annotations

from typing import Dict, Optional


class MemoryVault:
    def __init__(self) -> None:
        self.values: Dict[str, str] = {}

    def read(self, key: str) -> Optional[str]:
        return self.values.get(key)

    def write(self, key: str, value: str) -> None:
        self.values[key] = value

    def delete(self, key: str) -> None:
        self.values.pop(key, None)
