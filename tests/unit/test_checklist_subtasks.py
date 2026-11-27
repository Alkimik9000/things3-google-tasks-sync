"""Checklist items as Google subtasks: one-way, Things decides, nothing leaks back into Things."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

import pytest

from tests.fakes.sync_world import SyncWorld
from tests.fakes.things_fixture import START_SOMEDAY
from things_sync.engine.field_mapper import extractItemUuid


@pytest.fixture(name="subtask_world")
def subtaskWorld(world: SyncWorld) -> SyncWorld:
    world.configure(checklist_mode="subtasks")
    return world


def packingList(world: SyncWorld) -> Tuple[str, List[str]]:
    """A to-do with three checklist items, the second one already ticked."""
    todo: str = world.things.addToDo("Pack for the trip")
    items: List[str] = [
        world.things.addChecklistItem(todo, "Passport", index=0),
        world.things.addChecklistItem(todo, "Charger", done=True, index=1),
        world.things.addChecklistItem(todo, "Tickets", index=2),
    ]
    return todo, items


def subtasksOf(world: SyncWorld, todo: str) -> List[Dict[str, Any]]:
    return world.google.subtasks(world.link(todo).google_list_id, world.link(todo).google_id)


def shown(world: SyncWorld, todo: str) -> List[str]:
    """Subtasks as the Google app lists them: open ones in order, then the ticked ones."""
    children: List[Dict[str, Any]] = subtasksOf(world, todo)
    open_titles: List[str] = ["- " + child["title"] for child in children if child["status"] != "completed"]
    return open_titles + ["x " + child["title"] for child in children if child["status"] == "completed"]


def childId(world: SyncWorld, todo: str, title: str) -> str:
    return [child["id"] for child in subtasksOf(world, todo) if child["title"] == title][0]


def testChecklistBecomesSubtasksInOrder(subtask_world: SyncWorld) -> None:
    todo, items = packingList(subtask_world)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["status"] == "ok" and run["summary"]["converged"] is True
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "x Charger"]
    assert sorted(str(extractItemUuid(child["notes"])) for child in subtasksOf(subtask_world, todo)) == sorted(items)
    assert "Passport" not in subtask_world.googleTask(todo)["notes"]
    assert subtask_world.plan().actions == []


def testSecondRunWritesNothing(subtask_world: SyncWorld) -> None:
    packingList(subtask_world)
    subtask_world.apply()
    writes: int = len(subtask_world.google.writes)
    assert subtask_world.apply()["summary"]["planned"] == 0
    assert len(subtask_world.google.writes) == writes


def testChecklistEditsInThingsAreOneAction(subtask_world: SyncWorld) -> None:
    todo, items = packingList(subtask_world)
    subtask_world.apply()
    kept_id: str = childId(subtask_world, todo, "Passport")
    subtask_world.things.execute("UPDATE TMChecklistItem SET title = ? WHERE uuid = ?", ("Passport and visa", items[0]))
    subtask_world.things.execute("UPDATE TMChecklistItem SET status = 0 WHERE uuid = ?", (items[1],))
    subtask_world.things.execute("DELETE FROM TMChecklistItem WHERE uuid = ?", (items[2],))
    subtask_world.things.addChecklistItem(todo, "Sunscreen", index=3)
    plan_actions: List[Any] = subtask_world.plan().actions
    assert [action.kind for action in plan_actions] == ["google_checklist"]
    assert plan_actions[0].reason == "Checklist: add 1, update 2, remove 1"
    subtask_world.apply()
    assert shown(subtask_world, todo) == ["- Passport and visa", "- Charger", "- Sunscreen"]
    assert childId(subtask_world, todo, "Passport and visa") == kept_id
    assert subtask_world.plan().actions == []


def testNewItemIsPlacedAfterTheOneBeforeIt(subtask_world: SyncWorld) -> None:
    todo: str = subtask_world.things.addToDo("Shop")
    subtask_world.things.addChecklistItem(todo, "Milk", index=0)
    subtask_world.things.addChecklistItem(todo, "Eggs", index=2)
    subtask_world.apply()
    subtask_world.things.addChecklistItem(todo, "Bread", index=1)
    subtask_world.apply()
    assert shown(subtask_world, todo) == ["- Milk", "- Bread", "- Eggs"]


def testTickOnThePhoneIsUndoneAndNeverReachesThings(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    before: List[tuple] = subtask_world.things.dump()
    list_id: str = subtask_world.link(todo).google_list_id
    subtask_world.google.completeOnPhone(list_id, childId(subtask_world, todo, "Passport"))
    subtask_world.google.editOnPhone(list_id, childId(subtask_world, todo, "Tickets"), title="Tickets!!")
    run: Dict[str, Any] = subtask_world.apply()
    assert run["summary"]["by_kind"] == {"google_checklist": 1}
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "x Charger"]
    assert subtask_world.things.dump() == before
    assert subtask_world.writer.calls == [] and subtask_world.openReviews() == []


def testSubtaskDeletedOnThePhoneComesBack(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    subtask_world.google.deleteOnPhone(subtask_world.link(todo).google_list_id, childId(subtask_world, todo, "Tickets"))
    subtask_world.apply()
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "x Charger"]
    assert subtask_world.plan().actions == []


def testGeneratedSubtasksAreNeverCapturedIntoThings(subtask_world: SyncWorld) -> None:
    """Even dragged out of its task on the phone, a generated subtask must not come back as a new to-do."""
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    list_id: str = subtask_world.link(todo).google_list_id
    subtask_world.google.unindentOnPhone(list_id, childId(subtask_world, todo, "Tickets"))
    kinds: List[str] = subtask_world.kinds()
    assert kinds == ["google_checklist", "google_checklist"]
    subtask_world.apply()
    assert subtask_world.writer.calls == [] and subtask_world.openReviews() == []
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "x Charger"]
    assert subtask_world.google.allOpenTitles() == ["Pack for the trip", "Passport", "Tickets"]
    assert subtask_world.plan().actions == []


def testSubtasksMadeByHandOnThePhoneAreLeftAlone(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    link: Any = subtask_world.link(todo)
    subtask_world.google.addSubtaskOnPhone(link.google_list_id, link.google_id, "My own step")
    assert subtask_world.plan().actions == []
    assert "- My own step" in shown(subtask_world, todo)


def testCompletingTheToDoNeedsNoSubtaskWork(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    google_id: str = subtask_world.link(todo).google_id
    list_id: str = subtask_world.link(todo).google_list_id
    subtask_world.things.complete(todo)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["summary"]["by_kind"] == {"google_complete": 1}
    assert [child["status"] for child in subtask_world.google.subtasks(list_id, google_id)] == ["completed"] * 3
    assert subtask_world.plan().actions == []


def testRemovedToDoTakesItsSubtasksAlongWithoutTrippingTheGuard(subtask_world: SyncWorld) -> None:
    todo: str = subtask_world.things.addToDo("Big list")
    for index in range(15):
        subtask_world.things.addChecklistItem(todo, "Step " + str(index), index=index)
    subtask_world.things.addToDo("Other")
    subtask_world.apply()
    subtask_world.things.setColumn(todo, "trashed", 1)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["status"] == "ok" and run["summary"]["by_kind"] == {"google_remove": 1}
    assert subtask_world.google.allOpenTitles() == ["Other"]
    assert subtask_world.plan().actions == []


def testMovingListsCarriesTheSubtasks(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    child_ids: List[str] = [child["id"] for child in subtasksOf(subtask_world, todo)]
    subtask_world.things.setColumn(todo, "start", START_SOMEDAY)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["summary"]["by_kind"] == {"google_move": 1}
    assert subtask_world.link(todo).google_list_id == subtask_world.lists["someday"]
    assert [child["id"] for child in subtasksOf(subtask_world, todo)] == child_ids
    assert subtask_world.plan().actions == []


def testMoveAndChecklistChangeInOneRun(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    subtask_world.things.setColumn(todo, "start", START_SOMEDAY)
    subtask_world.things.addChecklistItem(todo, "Adapter", index=3)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["status"] == "ok" and run["summary"]["converged"] is True
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "- Adapter", "x Charger"]


def testSwitchingBackToNotesRemovesTheSubtasks(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    subtask_world.configure(checklist_mode="notes")
    subtask_world.apply()
    assert subtasksOf(subtask_world, todo) == []
    assert "☐ Passport" in subtask_world.googleTask(todo)["notes"] and "☑ Charger" in subtask_world.googleTask(todo)["notes"]
    assert subtask_world.plan().actions == []


def testSwitchingOnAddsSubtasksToAlreadyMirroredToDos(world: SyncWorld) -> None:
    todo, _ = packingList(world)
    world.apply()
    assert "☐ Passport" in world.googleTask(todo)["notes"]
    world.configure(checklist_mode="subtasks")
    assert world.kinds() == ["google_checklist", "google_update"]
    world.apply()
    assert shown(world, todo) == ["- Passport", "- Tickets", "x Charger"]
    assert "Passport" not in world.googleTask(todo)["notes"]


def testStateResetDoesNotDuplicateSubtasks(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    child_ids: List[str] = [child["id"] for child in subtasksOf(subtask_world, todo)]
    subtask_world.store.resetSyncState()
    assert subtask_world.kinds() == ["link_adopt"]
    subtask_world.apply()
    assert [child["id"] for child in subtasksOf(subtask_world, todo)] == child_ids
    assert subtask_world.openReviews() == [] and subtask_world.writer.calls == []


def testBlankChecklistRowsAreSkipped(subtask_world: SyncWorld) -> None:
    todo: str = subtask_world.things.addToDo("Sparse")
    subtask_world.things.addChecklistItem(todo, "   ", index=0)
    subtask_world.things.addChecklistItem(todo, "Real", index=1)
    subtask_world.apply()
    assert shown(subtask_world, todo) == ["- Real"]


def testNothingHappensWhenEditsAreNotMirrored(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.setPolicy(out_update="ignore")
    subtask_world.apply()
    assert subtasksOf(subtask_world, todo) == []
    assert subtask_world.plan().actions == []


def testReopenedToDoGetsItsChecklistBack(subtask_world: SyncWorld) -> None:
    todo, _ = packingList(subtask_world)
    subtask_world.apply()
    subtask_world.things.complete(todo)
    subtask_world.apply()
    subtask_world.things.setColumn(todo, "status", 0)
    run: Dict[str, Any] = subtask_world.apply()
    assert run["status"] == "ok" and run["summary"]["converged"] is True
    assert shown(subtask_world, todo) == ["- Passport", "- Tickets", "x Charger"]
