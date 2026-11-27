"""A stand-in for the Things writer that edits the synthetic database."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from tests.fakes.things_fixture import START_INBOX, ThingsFixture
from things_sync.sync_error import SyncError


class FakeThingsWriter:
    """Records every write so tests can assert exactly what touched Things."""

    def __init__(self, fixture: ThingsFixture) -> None:
        self.fixture: ThingsFixture = fixture
        self.calls: List[List[Any]] = []
        self.failures_left: int = 0

    def record(self, name: str, *arguments: Any) -> None:
        if self.failures_left > 0:
            self.failures_left -= 1
            raise SyncError("things_write_failed", "Things could not " + name + ".")
        self.calls.append([name] + list(arguments))

    def completeToDo(self, things_uuid: str) -> None:
        self.record("complete", things_uuid)
        self.fixture.complete(things_uuid)

    def reopenToDo(self, things_uuid: str) -> None:
        self.record("reopen", things_uuid)
        self.fixture.setColumn(things_uuid, "status", 0)

    def createInboxToDo(
        self, title: str, notes: str = "", deadline: Optional[str] = None, when_date: Optional[str] = None
    ) -> str:
        self.record("create", title, notes, deadline, when_date)
        return self.fixture.addToDo(title, start=START_INBOX, notes=notes, deadline=deadline, when=when_date)

    def updateToDo(self, things_uuid: str, fields: Dict[str, Any]) -> None:
        self.record("update", things_uuid, fields)
        if "title" in fields:
            self.fixture.setColumn(things_uuid, "title", fields["title"])
        if "notes" in fields:
            self.fixture.setColumn(things_uuid, "notes", fields["notes"])
        if "due" in fields:
            column: str = "deadline" if fields["due"]["target"] == "deadline" else "startDate"
            self.fixture.setDate(things_uuid, column, fields["due"]["date"])

    def callNames(self) -> List[str]:
        return [call[0] for call in self.calls]
