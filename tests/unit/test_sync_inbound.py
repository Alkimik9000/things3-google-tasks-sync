"""Changes made on Google: completions, new tasks, edits, deletions and conflicts."""

from __future__ import annotations

from typing import Any, Dict, List

from tests.fakes.sync_world import SyncWorld
from things_sync.engine.field_mapper import extractFooterUuid


def linkedToDo(world: SyncWorld, title: str = "Task", **columns: Any) -> str:
    todo: str = world.things.addToDo(title, **columns)
    world.apply()
    return todo


def phoneEdit(world: SyncWorld, todo: str, **changes: Any) -> None:
    world.google.editOnPhone(world.link(todo).google_list_id, world.link(todo).google_id, **changes)


# ---- completion ---------------------------------------------------------------


def testCompletionOnPhoneCompletesInThings(world: SyncWorld) -> None:
    """Also a regression: tasks checked off in Google's apps are hidden and used to be invisible."""
    todo: str = linkedToDo(world)
    world.google.completeOnPhone(world.lists["anytime"], world.link(todo).google_id)
    assert world.kinds() == ["things_complete"]
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "ok"
    assert world.things.readColumn(todo, "status") == 3
    assert world.writer.callNames() == ["complete"]
    assert world.link(todo).state == "closed"
    assert world.plan().actions == []


def testCompletionCanBeQueuedOrOverruled(world: SyncWorld) -> None:
    todo: str = linkedToDo(world)
    world.google.completeOnPhone(world.lists["anytime"], world.link(todo).google_id)
    world.setPolicy(in_complete="queue")
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["in_complete"]
    assert world.things.readColumn(todo, "status") == 0
    world.setPolicy(in_complete="ignore")
    world.apply()
    assert world.googleTask(todo)["status"] == "needsAction"
    assert world.things.readColumn(todo, "status") == 0
    assert world.openReviews() == []


# ---- capture ------------------------------------------------------------------


def testNewPhoneTaskIsCapturedIntoTheInbox(world: SyncWorld) -> None:
    linkedToDo(world)
    google_id: str = world.google.addOnPhone(world.lists["today"], "Buy stamps", notes="at the post office")
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "ok" and run["summary"]["converged"] is True
    assert world.writer.calls == [["create", "Buy stamps", "at the post office", None, None]]
    captured: Any = world.store.getLinkByGoogleId(google_id)
    assert captured is not None
    assert world.things.readColumn(captured.things_uuid, "start") == 0
    mirrored: Dict[str, Any] = world.google.find(world.lists["inbox"], google_id)
    assert extractFooterUuid(mirrored["notes"]) == captured.things_uuid
    assert world.google.openTasks(world.lists["today"]) == []
    assert world.plan().actions == []


def testCaptureNeverWritesAGoogleDateAsADeadlineByDefault(world: SyncWorld) -> None:
    """Regression: the old sync copied Google's date into the Things deadline."""
    linkedToDo(world)
    world.google.addOnPhone(world.lists["today"], "Dated", due="2999-01-01")
    world.apply()
    assert world.writer.calls[0][3] is None and world.writer.calls[0][4] is None
    assert "Date on Google: 2999-01-01" in world.writer.calls[0][2]


def testCaptureDateCanBecomeDeadlineWhenChosen(world: SyncWorld) -> None:
    linkedToDo(world)
    world.configure(capture_date_as="deadline")
    world.google.addOnPhone(world.lists["today"], "Dated", due="2999-01-01")
    world.apply()
    assert world.writer.calls[0][3] == "2999-01-01"


def testTasksAlreadyOnGoogleBeforeFirstSyncAreNeverCapturedOrDeleted(world: SyncWorld) -> None:
    """Regression: the old importer deleted Google tasks it did not recognise."""
    world.things.addToDo("Mine")
    leftover: str = world.google.addOnPhone(world.lists["anytime"], "Was here before")
    run: Dict[str, Any] = world.apply()
    assert run["summary"]["by_kind"] == {"google_create": 1, "review": 1}
    assert world.writer.calls == []
    assert world.google.find(world.lists["anytime"], leftover)["title"] == "Was here before"
    assert [item["kind"] for item in world.openReviews()] == ["leftover"]
    assert world.plan().actions == []


def testUniqueTitleMatchIsAdoptedOnFirstSyncOnly(world: SyncWorld) -> None:
    todo: str = world.things.addToDo("Renew passport")
    existing: str = world.google.addOnPhone(world.lists["someday"], "renew  passport")
    world.apply()
    assert world.link(todo).google_id == existing
    assert world.link(todo).google_list_id == world.lists["anytime"]
    assert world.google.allOpenTitles() == ["Renew passport"]


def testAmbiguousTitleMatchIsNotAdopted(world: SyncWorld) -> None:
    world.things.addToDo("Call")
    world.things.addToDo("Call")
    world.google.addOnPhone(world.lists["anytime"], "Call")
    world.apply()
    assert len(world.google.allOpenTitles()) == 3
    assert [item["kind"] for item in world.openReviews()] == ["leftover"]


def testBlankAndSubtaskEntriesAreLeftAlone(world: SyncWorld) -> None:
    todo: str = linkedToDo(world)
    world.google.addOnPhone(world.lists["today"], "   ")
    world.google.addSubtaskOnPhone(world.link(todo).google_list_id, world.link(todo).google_id, "child")
    assert world.plan().actions == []


def testCaptureCanBeQueued(world: SyncWorld) -> None:
    linkedToDo(world)
    world.setPolicy(in_capture="queue")
    world.google.addOnPhone(world.lists["today"], "Maybe")
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["in_capture"]
    assert world.writer.calls == []
    assert world.plan().actions == []


# ---- edits --------------------------------------------------------------------


def testTitleEditOnPhoneIsQueuedByDefault(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Edited on phone")
    world.apply()
    reviews: List[Dict[str, Any]] = world.openReviews()
    assert [item["kind"] for item in reviews] == ["in_edit_title"]
    assert reviews[0]["detail"]["google_value"] == "Edited on phone"
    assert reviews[0]["detail"]["things_value"] == "Original"
    assert world.things.readColumn(todo, "title") == "Original"
    assert world.googleTask(todo)["title"] == "Edited on phone"
    assert world.plan().actions == []


def testTitleEditCanBeAutomatic(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    world.setPolicy(in_edit_title="auto")
    phoneEdit(world, todo, title="Edited on phone")
    run: Dict[str, Any] = world.apply()
    assert world.things.readColumn(todo, "title") == "Edited on phone"
    assert run["summary"]["converged"] is True
    assert world.plan().actions == []


def testEditIgnoredMeansThingsWins(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    world.setPolicy(in_edit_title="ignore")
    phoneEdit(world, todo, title="Edited on phone")
    world.apply()
    assert world.googleTask(todo)["title"] == "Original"
    assert world.things.readColumn(todo, "title") == "Original"


def testEditOnBothSidesIsAConflict(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Phone version")
    world.things.setColumn(todo, "title", "Mac version")
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["conflict"]
    assert world.googleTask(todo)["title"] == "Phone version"
    assert world.things.readColumn(todo, "title") == "Mac version"


def testUnrelatedThingsChangeStillFlowsWhileAnEditWaits(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Phone version")
    world.things.setDate(todo, "deadline", "2999-03-03")
    world.apply()
    assert world.googleTask(todo)["due"].startswith("2999-03-03")
    assert world.googleTask(todo)["title"] == "Phone version"
    assert len(world.openReviews()) == 1


def testNotesEditExtractsOnlyTheUsersPart(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "With notes", notes="first line")
    world.setPolicy(in_edit_notes="auto")
    current: str = world.googleTask(todo)["notes"]
    phoneEdit(world, todo, notes=current.replace("first line", "first line\nadded on phone"))
    world.apply()
    assert world.things.readColumn(todo, "notes") == "first line\nadded on phone"
    assert world.plan().actions == []


def testTamperingWithTheGeneratedSectionIsRevertedQuietly(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "With notes", notes="body")
    phoneEdit(world, todo, notes="body")
    world.apply()
    assert world.openReviews() == []
    assert extractFooterUuid(world.googleTask(todo)["notes"]) == todo
    assert world.writer.calls == []


def testDateEditGoesToTheFieldItCameFrom(world: SyncWorld) -> None:
    """Regression: a When date must never be written back as a deadline."""
    todo: str = linkedToDo(world, "Scheduled", when="2999-05-05")
    world.setPolicy(in_edit_date="auto")
    phoneEdit(world, todo, due="2999-07-07T00:00:00.000Z")
    world.apply()
    assert world.writer.calls == [["update", todo, {"due": {"target": "when", "date": "2999-07-07"}}]]
    assert world.things.readColumn(todo, "deadline") is None


def testDateEditOnUndatedTaskIsAlwaysQueued(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "No date")
    world.setPolicy(in_edit_date="auto")
    phoneEdit(world, todo, due="2999-07-07T00:00:00.000Z")
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["in_edit_date"]
    assert world.writer.calls == []


def testReviewItemClosesItselfWhenTheSituationPasses(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Phone version")
    world.apply()
    assert len(world.openReviews()) == 1
    phoneEdit(world, todo, title="Original")
    world.apply()
    assert world.openReviews() == []


# ---- deletion and reopening ---------------------------------------------------


def testDeletionOnPhoneNeverTouchesThings(world: SyncWorld) -> None:
    """Regression: the old sync cancelled the Things to-do when its Google task was missing."""
    todo: str = linkedToDo(world, "Precious")
    world.google.deleteOnPhone(world.lists["anytime"], world.link(todo).google_id)
    run: Dict[str, Any] = world.apply()
    assert run["summary"]["by_kind"] == {"review": 1}
    assert world.writer.calls == []
    assert world.things.readColumn(todo, "status") == 0
    assert world.things.readColumn(todo, "trashed") == 0
    assert [item["kind"] for item in world.openReviews()] == ["in_delete"]
    assert world.plan().actions == []


def testDeletionIgnoredRecreatesOnGoogle(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Precious")
    old_id: str = world.link(todo).google_id
    world.setPolicy(in_delete="ignore")
    world.google.deleteOnPhone(world.lists["anytime"], old_id)
    world.apply()
    assert world.link(todo).google_id != old_id
    assert world.google.allOpenTitles() == ["Precious"]
    assert world.plan().actions == []


def testUncheckingOnPhoneAfterCompletionIsQueued(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Done")
    google_id: str = world.link(todo).google_id
    world.things.complete(todo)
    world.apply()
    world.google.uncheckOnPhone(world.lists["anytime"], google_id)
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["in_reopen"]
    assert world.things.readColumn(todo, "status") == 3
    world.setPolicy(in_reopen="ignore")
    world.apply()
    assert world.google.find(world.lists["anytime"], google_id)["status"] == "completed"


def testThingsWriteFailureIsReportedAndNothingElseBreaks(world: SyncWorld) -> None:
    todo: str = linkedToDo(world)
    other: str = world.things.addToDo("Other")
    world.google.completeOnPhone(world.lists["anytime"], world.link(todo).google_id)
    world.writer.failures_left = 3
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "partial"
    assert world.things.readColumn(todo, "status") == 0
    assert world.link(other).state == "active"
    retry: Dict[str, Any] = world.apply()
    assert retry["status"] == "ok"
    assert world.things.readColumn(todo, "status") == 3
