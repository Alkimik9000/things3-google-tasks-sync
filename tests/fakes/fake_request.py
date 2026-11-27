"""A pending call; mirrors the real client's request objects."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from tests.fakes.fake_http_error import FakeHttpError


class FakeRequest:
    def __init__(self, service: Any, action: Callable[[], Any]) -> None:
        self.service: Any = service
        self.action: Callable[[], Any] = action

    def execute(self) -> Any:
        if self.service.fail_with:
            raise FakeHttpError(self.service.fail_with.pop(0))
        return self.action()
