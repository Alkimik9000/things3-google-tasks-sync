"""Guards, locking, cancellation, paging, auth failures and scheduled-run rules."""

from __future__ import annotations

import threading
from typing import Any, Dict, List

import pytest

from tests.fakes.sync_world import SyncWorld
from things_sync.engine.run_lock import RunLock
from things_sync.engine.run_request import MODE_APPLY, RunRequest
from things_sync.google.google_tasks_client import GoogleTasksClient
from things_sync.sync_error import SyncError
from things_sync.utils import appFile


def addMany(world: SyncWorld, count: int) -> List[str]:
    return [world.things.addToDo("Task " + str(index).zfill(3)) for index in range(count)]


def testMassRemovalIsBlockedUntilConfirmed(world: SyncWorld) -> None:
    """Regression: a short read of Things used to wipe the Google lists."""
    todos: List[str] = addMany(world, 30)
    world.apply()
    for things_uuid in todos[:15]:
        world.things.trash(things_uuid)
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "blocked"
    assert [block["code"] for block in run["summary"]["blocks"]] == ["mass_removal"]
    assert len(world.google.allOpenTitles()) == 30
    confirmed: Dict[str, Any] = world.apply(confirmed=["mass_removal"])
    assert confirmed["status"] == "ok"
    assert len(world.google.allOpenTitles()) == 15


def testSuddenDropInThingsReadIsBlocked(world: SyncWorld) -> None:
    todos: List[str] = addMany(world, 20)
    world.apply()
    for things_uuid in todos[:15]:
        world.things.remove(things_uuid)
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "blocked"
    assert "things_read_drop" in [block["code"] for block in run["summary"]["blocks"]]
    assert len(world.google.allOpenTitles()) == 20


def testMassCompletionFromGoogleIsBlocked(world: SyncWorld) -> None:
    todos: List[str] = addMany(world, 12)
    world.apply()
    for things_uuid in todos:
        world.google.completeOnPhone(world.lists["anytime"], world.link(things_uuid).google_id)
    run: Dict[str, Any] = world.apply()
    assert run["status"] == "blocked"
    assert world.writer.calls == []


def testSmallRemovalsAreNotBlocked(world: SyncWorld) -> None:
    todos: List[str] = addMany(world, 3)
    world.apply()
    world.things.trash(todos[0])
    assert world.apply()["status"] == "ok"


def testEveryPageOfALongListIsRead(world: SyncWorld) -> None:
    """Regression: only the first page (20 or 100 tasks) used to be read, causing duplicates."""
    addMany(world, 250)
    first: Dict[str, Any] = world.apply()
    assert first["summary"]["done"] == 250
    assert len(world.client().listTasks(world.lists["anytime"])) == 250
    assert world.plan().actions == []


def testASecondRunCannotStartWhileOneIsRunning(world: SyncWorld) -> None:
    world.things.addToDo("One")
    with RunLock(appFile("run.lock")):
        with pytest.raises(SyncError) as caught:
            world.apply()
    assert caught.value.code == "locked"
    assert world.apply()["status"] == "ok"


def testCancellationStopsBetweenActionsAndStateStaysConsistent(world: SyncWorld) -> None:
    addMany(world, 10)
    cancel_event: threading.Event = threading.Event()
    original_insert: Any = world.google.insert
    calls: List[int] = []

    def insertThenCancel(list_id: str, body: Dict[str, Any], parent: Any = None, previous: Any = None) -> Dict[str, Any]:
        calls.append(1)
        if len(calls) == 3:
            cancel_event.set()
        return original_insert(list_id, body, parent, previous)

    world.google.insert = insertThenCancel  # type: ignore[method-assign]
    run: Dict[str, Any] = world.runner().run(RunRequest(mode=MODE_APPLY, cancel_event=cancel_event))
    assert run["status"] == "cancelled"
    assert len(world.store.listLinks()) == 3
    world.google.insert = original_insert  # type: ignore[method-assign]
    assert world.apply()["status"] == "ok"
    assert len(world.google.allOpenTitles()) == 10


def testApplyingAStalePreviewIsRefused(world: SyncWorld) -> None:
    world.things.addToDo("One")
    preview: Dict[str, Any] = world.dryRun()
    world.things.addToDo("Two")
    run: Dict[str, Any] = world.apply(expected_fingerprint=preview["plan_fingerprint"])
    assert run["status"] == "failed"
    assert run["summary"]["error_code"] == "plan_changed"
    assert world.google.writes == []


def testApplyingACurrentPreviewWorks(world: SyncWorld) -> None:
    world.things.addToDo("One")
    preview: Dict[str, Any] = world.dryRun()
    assert world.apply(expected_fingerprint=preview["plan_fingerprint"])["status"] == "ok"


def testUnboundConfigFailsWithAClearMessage(world: SyncWorld) -> None:
    world.configure(list_bindings={})
    run: Dict[str, Any] = world.dryRun()
    assert run["status"] == "failed"
    assert "Settings" in run["error"]


def testDeletedGoogleListIsAClearConfigError(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.google.removeList(world.lists["someday"])
    run: Dict[str, Any] = world.dryRun()
    assert run["status"] == "failed"
    assert "Someday" in run["error"] and "no longer exists" in run["error"]


def testExpiredSignInStopsTheRunWithAnActionableError(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.google.fail_with = [401]
    run: Dict[str, Any] = world.dryRun()
    assert run["status"] == "failed"
    assert run["summary"]["error_code"] == "reauth_required"
    assert "Sign in again" in run["error"]


def testThrottlingIsRetried(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.google.fail_with = [429, 503]
    assert world.apply()["status"] == "ok"


def testRetriesGiveUpEventually(world: SyncWorld) -> None:
    world.google.fail_with = [500] * 10
    client: GoogleTasksClient = world.client()
    with pytest.raises(SyncError) as caught:
        client.listTasks(world.lists["anytime"])
    assert caught.value.code == "google_api"


def testScheduledRunOnlyPreviewsUntilSettingsWereAppliedByHand(world: SyncWorld) -> None:
    world.things.addToDo("One")
    scheduled: Dict[str, Any] = world.apply(trigger="schedule")
    assert scheduled["mode"] == "dry_run"
    assert world.google.writes == []
    assert world.notifications[0][0] == "Things sync paused"
    world.apply()
    world.things.addToDo("Two")
    assert world.apply(trigger="schedule")["mode"] == "apply"
    assert world.google.allOpenTitles() == ["One", "Two"]
    world.configure(date_rule="none")
    assert world.apply(trigger="schedule")["mode"] == "dry_run"


def testScheduledFailureNotifiesOnce(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.apply()
    world.google.fail_with = [401]
    world.apply(trigger="schedule")
    assert world.notifications == [["Things sync needs attention", "Google sign-in has expired or was revoked. Sign in again."]]


def testEveryRunLeavesAHistoryRecordAndJournal(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.dryRun()
    applied: Dict[str, Any] = world.apply()
    runs: List[Dict[str, Any]] = world.store.listRuns()
    assert [run["mode"] for run in runs] == ["apply", "dry_run"]
    assert all(run["finished_at"] for run in runs)
    journal: List[Dict[str, Any]] = world.store.listActions(applied["id"])
    assert [(row["kind"], row["status"]) for row in journal] == [("google_create", "done")]
    assert journal[0]["google_id"] != ""
    assert world.store.taskTimeline(things_uuid=journal[0]["things_uuid"])[0]["kind"] == "google_create"


def testApplyBacksUpStateFirst(world: SyncWorld) -> None:
    world.things.addToDo("One")
    world.apply()
    assert len(world.store.listBackups()) == 1
