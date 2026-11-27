"""Reading Things: date decoding, the database snapshot and the app overlay."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytest

from tests.fakes.things_fixture import START_ANYTIME, START_INBOX, START_SOMEDAY, ThingsFixture
from things_sync.sync_error import SyncError
from things_sync.things.things_app_reader import ThingsAppReader
from things_sync.things.things_date_codec import decodeThingsDate, decodeThingsTime, encodeThingsDate, isSentinelDate
from things_sync.things.things_reader import ThingsReader
from things_sync.things.things_snapshot import ThingsSnapshot
from things_sync.things.things_snapshot_reader import ThingsSnapshotReader

TODAY: str = "2026-06-15"


def readFixture(fixture: ThingsFixture) -> ThingsSnapshot:
    return ThingsSnapshotReader(fixture.database_path).read(TODAY)


def testDateCodecMatchesValuesSeenInThings() -> None:
    packed: int = (2026 << 16) | (11 << 12) | (26 << 7)
    assert decodeThingsDate(packed) == "2026-11-26"
    assert encodeThingsDate("2026-11-26") == packed
    assert decodeThingsDate(None) is None
    assert decodeThingsDate(0) is None


def testDateCodecRejectsImpossibleDates() -> None:
    assert decodeThingsDate((2026 << 16) | (13 << 12) | (1 << 7)) is None


def testReminderTimeDecoding() -> None:
    assert decodeThingsTime((9 << 26) | (30 << 20)) == "09:30"
    assert decodeThingsTime(None) is None


def testSentinelDateIsRecognised() -> None:
    assert isSentinelDate("4001-01-01")
    assert not isSentinelDate("2026-01-01")
    assert not isSentinelDate(None)


def testBucketsAreDerivedFromStartAndDate(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    inbox: str = fixture.addToDo("in", start=START_INBOX)
    today: str = fixture.addToDo("today", when="2026-06-15")
    overdue: str = fixture.addToDo("overdue", when="2026-06-01")
    upcoming: str = fixture.addToDo("later", start=START_SOMEDAY, when="2026-07-01")
    anytime: str = fixture.addToDo("any", start=START_ANYTIME)
    someday: str = fixture.addToDo("some", start=START_SOMEDAY)
    snapshot: ThingsSnapshot = readFixture(fixture)
    buckets: Dict[str, str] = {uuid: task.bucket for uuid, task in snapshot.tasks.items()}
    assert buckets == {
        inbox: "inbox", today: "today", overdue: "today", upcoming: "upcoming", anytime: "anytime", someday: "someday"
    }


def testStructureIsResolvedThroughHeadingAndProject(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    area: str = fixture.addArea("Home")
    project: str = fixture.addProject("Renovate", area=area)
    heading: str = fixture.addHeading("Kitchen", project)
    todo: str = fixture.addToDo("Paint", heading=heading)
    tag: str = fixture.addTag("errand")
    fixture.tagTask(todo, tag)
    fixture.addChecklistItem(todo, "buy brush", done=True, index=0)
    fixture.addChecklistItem(todo, "buy paint", index=1)
    task: Any = readFixture(fixture).tasks[todo]
    assert (task.project_title, task.heading_title, task.area_title) == ("Renovate", "Kitchen", "Home")
    assert task.tags == ["errand"]
    assert [item["title"] for item in task.checklist] == ["buy brush", "buy paint"]
    assert task.checklist[0]["done"] is True


def testProjectsAndHeadingsAreNotToDos(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    project: str = fixture.addProject("A project")
    fixture.addHeading("A heading", project)
    todo: str = fixture.addToDo("Real to-do", project=project)
    snapshot: ThingsSnapshot = readFixture(fixture)
    assert list(snapshot.tasks.keys()) == [todo]
    assert [item["title"] for item in snapshot.projects] == ["A project"]


def testToDoInSomedayProjectIsSomeday(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    project: str = fixture.addProject("Later project", start=START_SOMEDAY)
    todo: str = fixture.addToDo("Child", project=project)
    assert readFixture(fixture).tasks[todo].bucket == "someday"


def testStatusesCoverEveryToDo(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    open_uuid: str = fixture.addToDo("open")
    done: str = fixture.addToDo("done")
    cancelled: str = fixture.addToDo("cancelled")
    trashed: str = fixture.addToDo("trashed")
    fixture.complete(done)
    fixture.cancel(cancelled)
    fixture.trash(trashed)
    snapshot: ThingsSnapshot = readFixture(fixture)
    assert snapshot.statusOf(open_uuid) == "open"
    assert snapshot.statusOf(done) == "completed"
    assert snapshot.statusOf(cancelled) == "canceled"
    assert snapshot.statusOf(trashed) == "trashed"
    assert snapshot.statusOf("unknown") == "missing"
    assert list(snapshot.tasks.keys()) == [open_uuid]


def testReadingNeverModifiesTheDatabase(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    fixture.addToDo("one")
    before: bytes = fixture.database_path.read_bytes()
    readFixture(fixture)
    assert fixture.database_path.read_bytes() == before


def testMissingDatabaseIsAClearError(tmp_path: Path) -> None:
    with pytest.raises(SyncError) as caught:
        ThingsSnapshotReader(tmp_path / "nope.sqlite").read()
    assert caught.value.code == "things_unavailable"


def testUnexpectedSchemaIsAClearError(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    fixture.execute("ALTER TABLE TMTask RENAME COLUMN startDate TO somethingElse")
    with pytest.raises(SyncError) as caught:
        readFixture(fixture)
    assert caught.value.code == "things_unavailable"


def testAuthTokenIsReadable(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    assert ThingsSnapshotReader(fixture.database_path).readAuthToken() == "fixture-token"


# ---- the app overlay ----------------------------------------------------------


def scriptedRunner(outputs: List[Tuple[int, str, str]]) -> Any:
    remaining: List[Tuple[int, str, str]] = list(outputs)

    def run(script: str) -> Tuple[int, str, str]:
        return remaining.pop(0)

    return run


def testAppReaderParsesListsAndPadsDates() -> None:
    output: str = "Today\tA1\t2026-6-5\t\nUpcoming\tB2\t2026-12-1\t2026-12-24\n"
    data: Dict[str, Any] = ThingsAppReader(scriptedRunner([(0, output, "")])).readLists()
    assert data["entries"]["A1"] == {"bucket": "today", "when_date": "2026-06-05", "deadline": None}
    assert data["entries"]["B2"] == {"bucket": "upcoming", "when_date": "2026-12-01", "deadline": "2026-12-24"}
    assert data["list_counts"]["today"] == 1


def testAppReaderPrefersTodayOverAnytime() -> None:
    output: str = "Anytime\tA1\t\t\nToday\tA1\t2026-6-5\t\n"
    data: Dict[str, Any] = ThingsAppReader(scriptedRunner([(0, output, "")])).readLists()
    assert data["entries"]["A1"]["bucket"] == "today"


def testAppReaderRetriesWhenThingsChangesMidRead() -> None:
    """Regression: the old exporter read properties by position and could pair the wrong rows."""
    good: str = "Inbox\tA1\t\t\n"
    reader: ThingsAppReader = ThingsAppReader(scriptedRunner([(0, "RETRY\n", ""), (0, good, "")]))
    assert list(reader.readLists()["entries"].keys()) == ["A1"]


def testAppReaderGivesUpAfterRepeatedChanges() -> None:
    reader: ThingsAppReader = ThingsAppReader(scriptedRunner([(0, "RETRY\n", "")] * 3))
    with pytest.raises(SyncError):
        reader.readLists()


def testReaderFallsBackToDatabaseWhenAppIsUnavailable(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    todo: str = fixture.addToDo("only in db", when="2020-01-01")
    app_reader: ThingsAppReader = ThingsAppReader(scriptedRunner([(1, "", "Not authorised to send Apple events")]))
    snapshot: ThingsSnapshot = ThingsReader(ThingsSnapshotReader(fixture.database_path), app_reader).read()
    assert snapshot.tasks[todo].bucket == "today"
    assert "Not authorised" in snapshot.warnings[0]


def testReaderLetsAppValuesWinAndCountsDisagreements(tmp_path: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(tmp_path / "t.sqlite")
    todo: str = fixture.addToDo("dated", when="2020-01-01", deadline="2020-02-02")
    output: str = "Today\t" + todo + "\t2020-1-1\t2020-2-3\n"
    app_reader: ThingsAppReader = ThingsAppReader(scriptedRunner([(0, output, "")]))
    snapshot: ThingsSnapshot = ThingsReader(ThingsSnapshotReader(fixture.database_path), app_reader).read()
    assert snapshot.tasks[todo].deadline == "2020-02-03"
    assert snapshot.diagnostics["date_mismatches"] == 1
    assert snapshot.diagnostics["app_matched"] == 1
