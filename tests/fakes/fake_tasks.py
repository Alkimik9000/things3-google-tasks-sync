"""The ``tasks()`` collection of the fake service."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from tests.fakes.fake_request import FakeRequest

DEFAULT_PAGE_SIZE: int = 20


class FakeTasks:
    def __init__(self, service: Any) -> None:
        self.service: Any = service

    def list(
        self,
        tasklist: str,
        maxResults: int = DEFAULT_PAGE_SIZE,
        showCompleted: bool = True,
        showHidden: bool = False,
        showDeleted: bool = False,
        pageToken: Optional[str] = None,
    ) -> FakeRequest:
        return FakeRequest(
            self.service,
            lambda: self.service.page(tasklist, maxResults, showCompleted, showHidden, showDeleted, pageToken),
        )

    def get(self, tasklist: str, task: str) -> FakeRequest:
        return FakeRequest(self.service, lambda: dict(self.service.find(tasklist, task)))

    def insert(
        self, tasklist: str, body: Dict[str, Any], parent: Optional[str] = None, previous: Optional[str] = None
    ) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.insert(tasklist, body, parent, previous))

    def patch(self, tasklist: str, task: str, body: Dict[str, Any]) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.patch(tasklist, task, body))

    def move(self, tasklist: str, task: str, destinationTasklist: Optional[str] = None) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.move(tasklist, task, destinationTasklist))

    def delete(self, tasklist: str, task: str) -> FakeRequest:
        return FakeRequest(self.service, lambda: self.service.delete(tasklist, task))
