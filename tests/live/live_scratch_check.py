"""Live check against the real Google Tasks API, confined to throwaway lists.

Run by hand:  venv/bin/python -m tests.live.live_scratch_check

Part A drives a synthetic Things database through every kind of change.
Part B mirrors the real Things data (read-only) into the scratch lists and
proves that a second plan is empty. The scratch lists are deleted at the end.
State and settings live in a temporary folder; the real ones are not touched.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from tests.fakes.fake_things_writer import FakeThingsWriter
from tests.fakes.things_fixture import START_INBOX, START_SOMEDAY, ThingsFixture
from things_sync.config.config_store import ConfigStore
from things_sync.config.sync_config import BUCKETS, BUCKET_LABELS, SyncConfig
from things_sync.engine.field_mapper import extractFooterUuid
from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.engine.sync_runner import SyncRunner
from things_sync.google.google_auth import GoogleAuth
from things_sync.google.google_task import GoogleTask
from things_sync.google.google_tasks_client import GoogleTasksClient
from things_sync.google.keychain_store import KeychainStore
from things_sync.store.state_store import StateStore
from things_sync.things.things_app_reader import ThingsAppReader
from things_sync.things.things_reader import ThingsReader
from things_sync.things.things_snapshot_reader import ThingsSnapshotReader
from things_sync.utils import HOME_ENV_VAR

SCRATCH_PREFIX: str = "zz-sync-scratch "
REAL_CREDENTIALS: Path = Path.home() / "Library" / "Application Support" / "Things3GoogleSync" / "credentials.json"
RESULTS: List[str] = []


def check(condition: bool, label: str) -> None:
    """Record one named check and stop at the first failure."""
    RESULTS.append(("PASS  " if condition else "FAIL  ") + label)
    sys.stdout.write(RESULTS[-1] + "\n")
    sys.stdout.flush()
    if not condition:
        raise AssertionError(label)


def makeClient() -> GoogleTasksClient:
    return GoogleTasksClient(GoogleAuth(REAL_CREDENTIALS, KeychainStore()).buildService)


def createScratchLists(client: GoogleTasksClient) -> Dict[str, str]:
    stamp: str = time.strftime("%H%M%S")
    return {bucket: client.createTaskList(SCRATCH_PREFIX + stamp + " " + BUCKET_LABELS[bucket])["id"] for bucket in BUCKETS}


def deleteScratchLists(client: GoogleTasksClient) -> int:
    """Delete every list this check created (recognised by its name prefix)."""
    removed: int = 0
    for task_list in client.listTaskLists():
        if task_list["title"].startswith(SCRATCH_PREFIX):
            client.deleteTaskList(task_list["id"])
            removed += 1
    return removed


def makeRunner(home: Path, reader: Any, client: GoogleTasksClient, writer: Optional[Any], lists: Dict[str, str]) -> SyncRunner:
    config_store: ConfigStore = ConfigStore(home / "config.json")
    config: SyncConfig = config_store.load()
    config.list_bindings = dict(lists)
    config_store.save(config)
    return SyncRunner(config_store, StateStore(home / "state.sqlite"), reader, client, writer)


def apply(runner: SyncRunner, confirmed: Optional[List[str]] = None) -> Dict[str, Any]:
    return runner.run(RunRequest(mode=MODE_APPLY, confirmed_blocks=confirmed or []))


def preview(runner: SyncRunner) -> Dict[str, Any]:
    return runner.run(RunRequest(mode=MODE_DRY_RUN))


def googleTaskOf(runner: SyncRunner, client: GoogleTasksClient, things_uuid: str) -> GoogleTask:
    link: Any = runner.store.getLink(things_uuid)
    return client.getTask(link.google_list_id, link.google_id)


def setPolicy(runner: SyncRunner, **choices: str) -> None:
    config: SyncConfig = runner.config_store.load()
    config.policy.update(choices)
    runner.config_store.save(config)


def checkOutbound(runner: SyncRunner, client: GoogleTasksClient, fixture: ThingsFixture, lists: Dict[str, str]) -> Dict[str, str]:
    todos: Dict[str, str] = {
        "hebrew": fixture.addToDo("🛒📍 קנה חלב ולחם", notes="שורה ראשונה\nשורה שנייה"),
        "long": fixture.addToDo("Long note", notes="א" * 13473),
        "dated": fixture.addToDo("Both dates", when="2031-05-05", deadline="2031-06-06"),
        "inbox": fixture.addToDo("Inbox item", start=START_INBOX),
        "move": fixture.addToDo("Will move"),
        "finish": fixture.addToDo("Will be completed"),
        "trash": fixture.addToDo("Will be trashed"),
        "twin_a": fixture.addToDo("Same title"),
        "twin_b": fixture.addToDo("Same title"),
    }
    fixture.addChecklistItem(todos["hebrew"], "פריט", done=True)
    first: Dict[str, Any] = apply(runner)
    check(first["status"] == "ok" and first["summary"]["done"] == 9, "A1 nine tasks created on Google")
    check(first["summary"]["converged"] is True, "A2 plan after apply is empty (real Google normalisation)")
    hebrew: GoogleTask = googleTaskOf(runner, client, todos["hebrew"])
    check(hebrew.title == "🛒📍 קנה חלב ולחם", "A3 Hebrew and emoji title round-trips")
    check(extractFooterUuid(hebrew.notes) == todos["hebrew"] and "☑ פריט" in hebrew.notes, "A4 footer and checklist present")
    long_task: GoogleTask = googleTaskOf(runner, client, todos["long"])
    check(len(long_task.notes) <= 8192 and "shortened" in long_task.notes, "A5 13k note accepted in shortened form")
    check(googleTaskOf(runner, client, todos["dated"]).due == "2031-06-06", "A6 deadline wins as the Google date")
    check(runner.store.getLink(todos["inbox"]).google_list_id == lists["inbox"], "A7 Inbox item is in the Inbox list")

    fixture.setColumn(todos["hebrew"], "title", "🛒📍 קנה חלב")
    fixture.setColumn(todos["move"], "start", START_SOMEDAY)
    fixture.setDate(todos["dated"], "deadline", None)
    fixture.complete(todos["finish"])
    fixture.trash(todos["trash"])
    old_id: str = runner.store.getLink(todos["move"]).google_id
    second: Dict[str, Any] = apply(runner)
    check(second["status"] == "ok" and second["summary"]["converged"] is True, "A8 changes applied and converged")
    check(googleTaskOf(runner, client, todos["hebrew"]).title == "🛒📍 קנה חלב", "A9 rename updated the same task")
    moved_link: Any = runner.store.getLink(todos["move"])
    check(moved_link.google_list_id == lists["someday"], "A10 task moved to the Someday list")
    check(moved_link.google_id == old_id, "A11 move kept the Google id (native move works)")
    check(googleTaskOf(runner, client, todos["dated"]).due == "2031-05-05", "A12 date fell back to the When date")
    finish_link: Any = runner.store.getLink(todos["finish"])
    check(client.getTask(finish_link.google_list_id, finish_link.google_id).status == "completed", "A13 completion mirrored")
    open_titles: List[str] = [task.title for task in client.listTasks(lists["anytime"]) if task.isOpen()]
    check("Will be trashed" not in open_titles, "A14 trashed to-do removed from Google")
    check(open_titles.count("Same title") == 2, "A15 duplicate titles stay two tasks")
    return todos


def checkInbound(
    runner: SyncRunner, client: GoogleTasksClient, fixture: ThingsFixture, writer: FakeThingsWriter, todos: Dict[str, str],
    lists: Dict[str, str],
) -> None:
    hebrew_link: Any = runner.store.getLink(todos["hebrew"])
    client.patchTask(hebrew_link.google_list_id, hebrew_link.google_id, {"title": "edited on phone"})
    twin_link: Any = runner.store.getLink(todos["twin_a"])
    client.completeTask(twin_link.google_list_id, twin_link.google_id)
    other_link: Any = runner.store.getLink(todos["twin_b"])
    client.deleteTask(other_link.google_list_id, other_link.google_id)
    client.insertTask(lists["today"], {"title": "captured from phone", "notes": "", "due": None})
    run: Dict[str, Any] = apply(runner)
    check(run["status"] == "ok" and run["summary"]["converged"] is True, "A16 inbound changes handled and converged")
    kinds: List[str] = sorted(item["kind"] for item in runner.store.listReviewItems("open"))
    check(kinds == ["in_delete", "in_edit_title"], "A17 edit and deletion wait in review")
    check(fixture.readColumn(todos["hebrew"], "title") == "🛒📍 קנה חלב", "A18 queued edit did not change Things")
    check(fixture.readColumn(todos["twin_a"], "status") == 3, "A19 phone completion completed the to-do")
    check(fixture.readColumn(todos["twin_b"], "status") == 0, "A20 phone deletion left the to-do open")
    check("create" in writer.callNames(), "A21 new phone task captured")
    inbox_titles: List[str] = [task.title for task in client.listTasks(lists["inbox"]) if task.isOpen()]
    check("captured from phone" in inbox_titles, "A22 captured task now mirrors the Inbox")


def checkRelinkAndPaging(runner: SyncRunner, client: GoogleTasksClient, fixture: ThingsFixture) -> None:
    active_before: int = runner.store.countLinks()
    runner.store.resetSyncState()
    plan: Dict[str, Any] = preview(runner)
    kinds: Dict[str, int] = plan["summary"]["by_kind"]
    check(kinds.get("google_create", 0) == 1, "A23 after state loss only the deleted task would be re-created")
    check(kinds.get("link_adopt", 0) == active_before - 1, "A24 every surviving task re-links by its footer")
    for index in range(105):
        fixture.addToDo("Bulk " + str(index).zfill(3), start=START_SOMEDAY)
    bulk: Dict[str, Any] = apply(runner)
    check(bulk["status"] == "ok" and bulk["summary"]["converged"] is True, "A25 105 more tasks created; list now spans pages")
    check(preview(runner)["summary"]["planned"] == 0, "A26 paged list reads back completely (no re-creates)")


def runSyntheticPart(client: GoogleTasksClient, lists: Dict[str, str], work_dir: Path) -> None:
    fixture: ThingsFixture = ThingsFixture(work_dir / "things.sqlite")
    writer: FakeThingsWriter = FakeThingsWriter(fixture)
    reader: ThingsReader = ThingsReader(ThingsSnapshotReader(fixture.database_path), None)
    runner: SyncRunner = makeRunner(work_dir / "home-a", reader, client, writer, lists)
    todos: Dict[str, str] = checkOutbound(runner, client, fixture, lists)
    checkInbound(runner, client, fixture, writer, todos, lists)
    checkRelinkAndPaging(runner, client, fixture)
    runner.store.close()


def runRealDataPart(client: GoogleTasksClient, lists: Dict[str, str], work_dir: Path) -> None:
    """Real Things, read-only (no writer is supplied), mirrored into the scratch lists."""
    reader: ThingsReader = ThingsReader(ThingsSnapshotReader(), ThingsAppReader())
    runner: SyncRunner = makeRunner(work_dir / "home-b", reader, client, None, lists)
    first: Dict[str, Any] = apply(runner)
    summary: Dict[str, Any] = first["summary"]
    check(first["status"] == "ok", "B1 real Things data mirrored into scratch lists")
    check(summary["done"] == summary["in_scope"] and summary["failed"] == 0, "B2 one Google task per in-scope to-do")
    check(summary["converged"] is True, "B3 verification plan after apply is empty")
    again: Dict[str, Any] = preview(runner)
    check(again["summary"]["planned"] == 0, "B4 a later preview still plans nothing")
    open_on_google: int = sum(1 for list_id in lists.values() for task in client.listTasks(list_id) if task.isOpen())
    check(open_on_google == summary["in_scope"], "B5 Google open count equals Things in-scope count")
    sys.stdout.write("      in scope: " + str(summary["in_scope"]) + ", by list: " + str(summary["in_scope_by_bucket"]) + "\n")
    runner.store.close()


def main() -> int:
    work_dir: Path = Path(tempfile.mkdtemp(prefix="things-sync-live-"))
    os.environ[HOME_ENV_VAR] = str(work_dir / "app-home")
    client: GoogleTasksClient = makeClient()
    lists_before: List[str] = sorted(task_list["title"] for task_list in client.listTaskLists())
    lists: Dict[str, str] = createScratchLists(client)
    try:
        runSyntheticPart(client, lists, work_dir)
        time.sleep(1.1)
        runRealDataPart(client, createScratchLists(client), work_dir)
    finally:
        removed: int = deleteScratchLists(client)
        sys.stdout.write("scratch lists deleted: " + str(removed) + "\n")
    lists_after: List[str] = sorted(task_list["title"] for task_list in client.listTaskLists())
    check(lists_before == lists_after, "C1 the account's own lists are exactly as before")
    sys.stdout.write("requests made: " + str(client.request_count) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
