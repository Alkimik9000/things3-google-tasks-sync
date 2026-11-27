"""An error shaped like googleapiclient's HttpError."""

from __future__ import annotations

from typing import Any

from tests.fakes.fake_response import FakeResponse


class FakeHttpError(Exception):
    """Carries ``resp.status`` the way the real client's error does."""

    def __init__(self, status: int, reason: str = "") -> None:
        super().__init__("HTTP " + str(status) + " " + reason)
        self.resp: Any = FakeResponse(status)
