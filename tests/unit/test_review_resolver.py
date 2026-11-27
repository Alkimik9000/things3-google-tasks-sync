"""Decisions taken in the Review screen: each one must do exactly what its label says."""

from __future__ import annotations

from typing import Any, Dict, List

from tests.fakes.sync_world import SyncWorld


def linkedToDo(world: SyncWorld, title: str = "Task", **columns: Any) -> str:
    todo: str = world.things.addToDo(title, **columns)
    world.apply()
    return todo


def phoneEdit(world: SyncWorld, todo: str, **changes: Any) -> None:
    world.google.editOnPhone(world.link(todo).google_list_id, world.link(todo).google_id, **changes)


def queuedTitleEdit(world: SyncWorld) -> str:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Phone version")
    world.apply()
    return todo


def assertSettled(world: SyncWorld) -> None:
    """Nothing is waiting and the next sync has nothing to do."""
    assert world.openReviews() == []
    assert world.plan().actions == []


# ---- edits and conflicts --------------------------------------------------------


def testAcceptingATitleEditWritesItToThings(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    result: Dict[str, Any] = world.decide("accept_google")
    assert result["failed"] == []
    assert world.things.readColumn(todo, "title") == "Phone version"
    assert world.writer.calls == [["update", todo, {"title": "Phone version"}]]
    assertSettled(world)


def testKeepingTheThingsVersionOverwritesGoogle(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    world.decide("keep_things")
    assert world.googleTask(todo)["title"] == "Original"
    assert world.writer.calls == []
    assertSettled(world)


def testLeavingBothKeepsBothAndStopsAsking(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    world.decide("leave_both")
    assert world.googleTask(todo)["title"] == "Phone version"
    assert world.things.readColumn(todo, "title") == "Original"
    assertSettled(world)
    world.things.setColumn(todo, "title", "Changed later in Things")
    world.apply()
    assert world.googleTask(todo)["title"] == "Changed later in Things"


def testConflictCanBeSettledEitherWay(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Original")
    phoneEdit(world, todo, title="Phone version")
    world.things.setColumn(todo, "title", "Mac version")
    world.apply()
    world.decide("keep_things")
    assert world.googleTask(todo)["title"] == "Mac version"
    assertSettled(world)


def testAcceptingADateEditNeedsToKnowWhichDate(world: SyncWorld) -> None:
    """A Google date on an undated to-do is never guessed to be a deadline."""
    todo: str = linkedToDo(world, "No date")
    phoneEdit(world, todo, due="2999-07-07T00:00:00.000Z")
    world.apply()
    refused: Dict[str, Any] = world.decide("accept_google")
    assert len(refused["failed"]) == 1 and "deadline or a When date" in refused["failed"][0]["error"]
    assert world.writer.calls == []
    assert len(world.openReviews()) == 1
    accepted: Dict[str, Any] = world.decide("accept_google", date_target="when")
    assert accepted["sync_suggested"] is True
    assert world.writer.calls == [["update", todo, {"due": {"target": "when", "date": "2999-07-07"}}]]
    assert world.things.readColumn(todo, "deadline") is None
    world.apply()
    assert world.link(todo).google_list_id == world.lists["upcoming"]
    assert world.googleTask(todo)["due"].startswith("2999-07-07")
    assertSettled(world)


def testShortenedNoteCannotReplaceTheThingsNote(world: SyncWorld) -> None:
    long_note: str = "line of text that repeats\n" * 600
    todo: str = linkedToDo(world, "Long", notes=long_note)
    current: str = world.googleTask(todo)["notes"]
    phoneEdit(world, todo, notes="typed on phone\n" + current)
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["in_edit_notes"]
    refused: Dict[str, Any] = world.decide("accept_google")
    assert "shortened" in refused["failed"][0]["error"]
    assert world.things.readColumn(todo, "notes") == long_note
    assert world.writer.calls == []


# ---- completion, deletion, reopening ---------------------------------------------


def testQueuedCompletionCanBeAppliedOrUndone(world: SyncWorld) -> None:
    world.setPolicy(in_complete="queue")
    first: str = linkedToDo(world, "First")
    world.google.completeOnPhone(world.lists["anytime"], world.link(first).google_id)
    world.apply()
    world.decide("complete_things")
    assert world.things.readColumn(first, "status") == 3
    assertSettled(world)
    second: str = linkedToDo(world, "Second")
    world.google.completeOnPhone(world.lists["anytime"], world.link(second).google_id)
    world.apply()
    world.decide("reopen_google")
    assert world.googleTask(second)["status"] == "needsAction"
    assert world.things.readColumn(second, "status") == 0
    assertSettled(world)


def deletedOnPhone(world: SyncWorld, title: str) -> str:
    todo: str = linkedToDo(world, title)
    world.google.deleteOnPhone(world.lists["anytime"], world.link(todo).google_id)
    world.apply()
    return todo


def testDeletedTaskCanBePutBack(world: SyncWorld) -> None:
    todo: str = deletedOnPhone(world, "Precious")
    world.decide("restore_google")
    assert world.google.allOpenTitles() == ["Precious"]
    assert world.writer.calls == []
    assert world.things.readColumn(todo, "status") == 0
    assertSettled(world)


def testDeletedTaskCanCompleteTheToDoOnlyWhenChosen(world: SyncWorld) -> None:
    todo: str = deletedOnPhone(world, "Was done anyway")
    world.decide("complete_things")
    assert world.writer.calls == [["complete", todo]]
    assert world.things.readColumn(todo, "status") == 3
    assert world.things.readColumn(todo, "trashed") == 0
    assertSettled(world)


def testStopSyncingLeavesThingsAloneAndCanBeResumed(world: SyncWorld) -> None:
    todo: str = deletedOnPhone(world, "Mac only")
    world.decide("stop_syncing")
    assert world.writer.calls == []
    assert world.things.readColumn(todo, "status") == 0
    assert world.google.allOpenTitles() == []
    assertSettled(world)
    assert world.dryRun()["summary"]["excluded"] == {"unlinked_by_user": 1}
    world.store.closeLink(todo, "resumed")
    world.apply()
    assert world.google.allOpenTitles() == ["Mac only"]


def testUncheckedTaskCanReopenThingsOrBeCompletedAgain(world: SyncWorld) -> None:
    todo: str = linkedToDo(world, "Done")
    google_id: str = world.link(todo).google_id
    world.things.complete(todo)
    world.apply()
    world.google.uncheckOnPhone(world.lists["anytime"], google_id)
    world.apply()
    world.decide("reopen_things")
    assert world.writer.calls == [["reopen", todo]]
    assert world.things.readColumn(todo, "status") == 0
    world.apply()
    assert world.googleTask(todo)["status"] == "needsAction"
    assertSettled(world)


# ---- Google tasks that never came from Things ------------------------------------


def leftoverTasks(world: SyncWorld) -> List[str]:
    """Two tasks that were on Google before the first sync."""
    google_ids: List[str] = [
        world.google.addOnPhone(world.lists["today"], "Old phone task"),
        world.google.addOnPhone(world.lists["today"], "Another old one", notes="with a note"),
    ]
    world.apply()
    assert [item["kind"] for item in world.openReviews()] == ["leftover", "leftover"]
    return google_ids


def testLeftoverCanBeCapturedIntoTheInbox(world: SyncWorld) -> None:
    leftoverTasks(world)
    result: Dict[str, Any] = world.decide("capture")
    assert len(result["resolved"]) == 2
    assert sorted(call[1] for call in world.writer.calls) == ["Another old one", "Old phone task"]
    world.apply()
    assertSettled(world)
    assert world.google.allOpenTitles() == ["Another old one", "Old phone task"]


def testLeftoverCanStayOnGoogleWithoutBeingAskedAgain(world: SyncWorld) -> None:
    leftoverTasks(world)
    world.decide("keep_google")
    assert world.writer.calls == []
    assert world.google.allOpenTitles() == ["Another old one", "Old phone task"]
    world.apply()
    assertSettled(world)


def testLeftoverCanBeDeletedFromGoogleOnlyByChoice(world: SyncWorld) -> None:
    leftoverTasks(world)
    world.decide("delete_google")
    assert world.google.allOpenTitles() == []
    assert world.writer.calls == []
    assertSettled(world)


# ---- the mechanics ---------------------------------------------------------------


def testChoiceThatDoesNotFitIsRefusedAndNothingChanges(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    result: Dict[str, Any] = world.decide("delete_google")
    assert result["resolved"] == [] and len(result["failed"]) == 1
    assert world.googleTask(todo)["title"] == "Phone version"
    assert len(world.openReviews()) == 1


def testDecisionsAreJournaledAsARun(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    result: Dict[str, Any] = world.decide("accept_google")
    run: Any = world.store.getRun(result["run_id"])
    assert run["mode"] == "review" and run["status"] == "ok"
    assert [action["kind"] for action in world.store.listActions(result["run_id"])] == ["things_update"]
    assert [action["status"] for action in world.store.taskTimeline(things_uuid=todo)][0] == "done"


def testThingsFailureKeepsTheItemOpen(world: SyncWorld) -> None:
    todo: str = queuedTitleEdit(world)
    world.writer.failures_left = 1
    result: Dict[str, Any] = world.decide("accept_google")
    assert len(result["failed"]) == 1
    assert world.things.readColumn(todo, "title") == "Original"
    assert len(world.openReviews()) == 1
    assert world.store.getRun(result["run_id"])["status"] == "partial"
    world.decide("accept_google")
    assert world.things.readColumn(todo, "title") == "Phone version"
