"""The ``resp`` part of an HTTP error."""

from __future__ import annotations


class FakeResponse:
    def __init__(self, status: int) -> None:
        self.status: int = status
