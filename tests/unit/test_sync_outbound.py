"""Things -> Google mirroring, end to end against the fake Google service."""

from __future__ import annotations

from typing import Any, Dict, List

from tests.fakes.fake_http_error import FakeHttpError
from tests.fakes.sync_world import SyncWorld
from tests.fakes.things_fixture import START_INBOX, START_SOMEDAY
from things_sync.engine.field_mapper import extractFooterUuid


def testDryRunWritesNothingAnywhere(world: SyncWorld) -> None:
    world.things.addToDo("Buy milk")
    before: List[tuple] = world.things.dump()
    run: Dict[str, Any] = world.dryRun()
    assert run["status"] == "ok"
    assert run["summary"]["by_kind"] == {"google_create": 1}
    assert world.google.writes == []
    assert world.things.dump() == before
    assert world.store.listLinks() == []
    assert world.writer.calls == []


def testFirstApplyCreatesTasksInTheBoundLists(world: SyncWorld) -> None:
    inbox: str = world.things.addToDo("In", start=START_INBOX)
    today: str = world.things.addToDo("Today", when="2020-01-01")
    upcoming: str = world.things.addToDo("Soon", when="2999-01-01")
    anytime: str = world.things.addToDo("Any")
    someday: str = world.things.addToDo("Some", start=START_SOMEDAY)
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "ok"
    expected: Dict[str, str] = {inbox: "inbox", today: "today", upcoming: "upcoming", anytime: "anytime", someday: "someday"}
    for things_uuid, bucket in expected.items():
        assert world.link(things_uuid).google_list_id == world.lists[bucket]
        assert extractFooterUuid(world.googleTask(things_uuid)["notes"]) == things_uuid


def testSecondRunIsANoOp(world: SyncWorld) -> None:
    """Regression: the old importer re-sent every task on every run."""
    for index in range(5):
        world.things.addToDo("Task " + str(index), notes="note", deadline="2026-03-0" + str(index + 1))
    first: Dict[str, Any] = world.apply()
    assert first["summary"]["converged"] is True
    writes_after_first: int = len(world.google.writes)
    assert world.plan().actions == []
    second: Dict[str, Any] = world.apply()
    assert second["summary"]["planned"] == 0
    assert len(world.google.writes) == writes_after_first


def testRenameUpdatesTheSameGoogleTask(world: SyncWorld) -> None:
    """Regression: matching by title turned a rename into delete + create."""
    todo: str = world.things.addToDo("Old name")
    world.apply()
    google_id: str = world.link(todo).google_id
    world.things.setColumn(todo, "title", "New name")
    assert world.kinds() == ["google_update"]
    world.apply()
    assert world.link(todo).google_id == google_id
    assert world.googleTask(todo)["title"] == "New name"
    assert world.google.allOpenTitles() == ["New name"]


def testDuplicateTitlesStaySeparate(world: SyncWorld) -> None:
    """Regression: two to-dos with one title used to collapse into one Google task."""
    first: str = world.things.addToDo("Call bank")
    second: str = world.things.addToDo("Call bank")
    world.apply()
    assert world.link(first).google_id != world.link(second).google_id
    assert world.google.allOpenTitles() == ["Call bank", "Call bank"]


def testMoveBetweenThingsListsMovesTheGoogleTask(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Flexible")
    world.apply()
    world.things.setColumn(todo, "start", START_SOMEDAY)
    assert world.kinds() == ["google_move"]
    world.apply()
    assert world.link(todo).google_list_id == world.lists["someday"]
    assert len(world.google.openTasks(world.lists["anytime"])) == 0
    assert world.plan().actions == []


def testMoveFallsBackToCopyWhenGoogleRefuses(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Flexible")
    world.apply()
    world.google.move_supported = False
    world.things.setColumn(todo, "start", START_SOMEDAY)
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "ok"
    assert [item["title"] for item in world.google.openTasks(world.lists["someday"])] == ["Flexible"]
    assert world.google.openTasks(world.lists["anytime"]) == []
    assert world.plan().actions == []


def testCompletionInThingsCompletesOnGoogle(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Finish me")
    world.apply()
    google_id: str = world.link(todo).google_id
    world.things.complete(todo)
    assert world.kinds() == ["google_complete"]
    world.apply()
    assert world.google.find(world.lists["anytime"], google_id)["status"] == "completed"
    assert world.link(todo).state == "closed"
    assert world.plan().actions == []


def testCompletionCanRemoveInstead(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Finish me")
    world.apply()
    world.configure(completion_on_google="remove")
    world.things.complete(todo)
    world.apply()
    assert world.google.tasks_by_list[world.lists["anytime"]] == {}


def testCancelledTrashedAndDeletedToDosLeaveGoogle(world: SyncWorld) -> None:
    cancelled: str = world.things.addToDo("Cancelled")
    trashed: str = world.things.addToDo("Trashed")
    deleted: str = world.things.addToDo("Deleted")
    world.things.addToDo("Stays")
    world.apply()
    world.things.cancel(cancelled)
    world.things.trash(trashed)
    world.things.remove(deleted)
    assert world.kinds() == ["google_remove"] * 3
    world.apply()
    assert world.google.allOpenTitles() == ["Stays"]


def testReopenedToDoReusesItsGoogleTask(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Back again")
    world.apply()
    google_id: str = world.link(todo).google_id
    world.things.complete(todo)
    world.apply()
    world.things.setColumn(todo, "status", 0)
    world.apply()
    assert world.link(todo).google_id == google_id
    assert world.link(todo).state == "active"
    assert world.googleTask(todo)["status"] == "needsAction"
    assert world.plan().actions == []


def testDateRuleAndClearingADate(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Dated", when="2999-05-05", deadline="2999-06-06")
    world.apply()
    assert world.googleTask(todo)["due"].startswith("2999-06-06")
    assert world.link(todo).date_source == "deadline"
    world.things.setDate(todo, "deadline", None)
    world.apply()
    assert world.googleTask(todo)["due"].startswith("2999-05-05")
    assert world.link(todo).date_source == "when"
    world.configure(date_rule="deadline_only")
    world.apply()
    assert "due" not in world.googleTask(todo)


def testScopeChangeRemovesFromGoogleAndComesBack(world: SyncWorld) -> None:
    area: str = world.things.addArea("Work")
    todo: str = world.things.addToDo("Work item", area=area)
    world.apply()
    world.configure(area_filter_mode="exclude", area_filter_uuids=[area])
    assert world.kinds() == ["google_remove"]
    world.apply()
    assert world.google.allOpenTitles() == []
    world.configure(area_filter_mode="all")
    world.apply()
    assert world.google.allOpenTitles() == ["Work item"]
    assert world.link(todo).state == "active"


def testTemplatesAndTrashedProjectsAreNeverMirrored(world: SyncWorld) -> None:
    """Regression: the old export pushed repeating templates and children of trashed projects."""
    world.things.addRepeatingTemplate("Every Monday")
    project: str = world.things.addProject("Dead project")
    world.things.addToDo("Orphan child", project=project)
    world.things.trash(project)
    world.things.addToDo("Real")
    run: Dict[str, Any] = world.apply()
    assert world.google.allOpenTitles() == ["Real"]
    assert run["summary"]["excluded"] == {"repeating_template": 1, "inactive_project": 1}


def testOutboundPolicyIgnoreSkipsThatKind(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Keep on Google")
    world.apply()
    world.setPolicy(out_remove="ignore")
    world.things.trash(todo)
    assert world.plan().actions == []
    assert world.google.allOpenTitles() == ["Keep on Google"]


def testGoogleNormalisationNeverLooksLikeAnEdit(world: SyncWorld) -> None:
    """Regression: comparing what was sent with what Google stores caused endless updates."""
    world.things.addToDo("Spaces", notes="trailing spaces   \n\n")
    world.apply()
    assert world.plan().actions == []
    assert world.openReviews() == []


def testFailedActionIsReportedAndRetriedNextRun(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.things.addToDo("Two")
    client_failures: List[int] = [400]
    original_insert: Any = world.google.insert

    def flakyInsert(list_id: str, body: Dict[str, Any], parent: Any = None, previous: Any = None) -> Dict[str, Any]:
        if client_failures:
            raise FakeHttpError(client_failures.pop(0))
        return original_insert(list_id, body, parent, previous)

    world.google.insert = flakyInsert  # type: ignore[method-assign]
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "partial"
    assert run["summary"]["done"] == 1 and run["summary"]["failed"] == 1
    statuses: List[str] = sorted(action["status"] for action in world.store.listActions(run["id"]))
    assert statuses == ["done", "failed"]
    second: Dict[str, Any] = world.apply()
    assert second["status"] == "ok"
    assert world.google.allOpenTitles() == ["One", "Two"]


def testStateLossIsRepairedFromFooters(world: SyncWorld) -> None:
    """After a state reset every task is re-linked by its footer; nothing is duplicated."""
    for index in range(4):
        world.things.addToDo("Task " + str(index))
    world.apply()
    world.store.resetSyncState()
    assert world.kinds() == ["link_adopt"] * 4
    world.apply()
    assert len(world.google.allOpenTitles()) == 4
    assert world.plan().actions == []
