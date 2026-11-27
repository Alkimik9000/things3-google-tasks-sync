"""The ``tasklists()`` collection of the fake service."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from tests.fakes.fake_request import FakeRequest

DEFAULT_PAGE_SIZE: int = 20


class FakeTaskLists:
    def __init__(self, service: Any) -> None:
        self.service: Any = service

    def list(self, maxResults: int = DEFAULT_PAGE_SIZE, pageToken: Optional[str] = None) -> FakeRequest:
        return FakeRequest(self.service, lambda: {"items": [dict(item) for item in self.service.task_lists]})

    def insert(self, body: Dict[str, Any]) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.addList(body["title"]))

    def delete(self, tasklist: str) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.removeList(tasklist))
