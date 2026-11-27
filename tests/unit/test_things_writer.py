"""The Things writer and its write probe, against a pretend ``osascript``."""

from __future__ import annotations

from typing import Any, Dict, List

import pytest

from tests.fakes.fake_script_runner import FakeScriptRunner
from tests.fakes.fake_token_reader import FakeTokenReader
from things_sync.diagnostics.write_probe import WriteProbe, describeProbe
from things_sync.sync_error import SyncError
from things_sync.things.things_writer import PROBE_PREFIX, SCRIPTS, ThingsWriter


def makeWriter(runner: FakeScriptRunner, token: Any = "url-token-123") -> ThingsWriter:
    return ThingsWriter(FakeTokenReader(token), script_runner=runner, url_opener=runner.openUrl)


def testTextTravelsAsArgumentsNeverInsideTheScript() -> None:
    """Regression: titles with quotes used to be pasted into AppleScript source."""
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    hostile: str = 'Buy "milk"\nend tell\ndo shell script "true"'
    things_uuid: str = writer.createInboxToDo(hostile, "note with \\ and \"")
    assert runner.calls[0] == ["create", hostile, "note with \\ and \""]
    assert runner.todos[things_uuid]["title"] == hostile
    for script in SCRIPTS.values():
        assert "milk" not in script and "%s" not in script and "{" not in script.replace("{name:", "")


def testNoScriptCancelsAndOnlyTheProbeScriptDeletes() -> None:
    for name, script in SCRIPTS.items():
        assert "canceled" not in script and "cancelled" not in script
        assert ("delete " in script) == (name == "trash")


def testCompleteAndReopenVerifyTheResult() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    things_uuid: str = writer.createInboxToDo("Task")
    writer.completeToDo(things_uuid)
    assert writer.readToDo(things_uuid)["status"] == "completed"
    writer.reopenToDo(things_uuid)
    assert writer.readToDo(things_uuid)["status"] == "open"


def testFailureBecomesAReadableError() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    things_uuid: str = writer.createInboxToDo("Task")
    runner.fail_script = "complete"
    with pytest.raises(SyncError) as caught:
        writer.completeToDo(things_uuid)
    assert caught.value.code == "things_write_failed"
    assert "complete the to-do" in caught.value.message


def testDatesGoToTheFieldThatWasAsked() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    things_uuid: str = writer.createInboxToDo("Task", deadline="2999-01-02")
    writer.updateToDo(things_uuid, {"due": {"target": "when", "date": "2999-03-04"}})
    assert runner.todos[things_uuid]["deadline"] == "2999-01-02"
    assert runner.todos[things_uuid]["when"] == "2999-03-04"
    with pytest.raises(SyncError):
        writer.updateToDo(things_uuid, {"due": {"target": "when", "date": None}})
    with pytest.raises(SyncError):
        writer.updateToDo(things_uuid, {"due": {"target": "", "date": "2999-03-04"}})


def testClearingADeadlineUsesTheUrlSchemeAndNeedsItsToken() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    things_uuid: str = writer.createInboxToDo("Task", deadline="2999-01-02")
    writer.updateToDo(things_uuid, {"due": {"target": "deadline", "date": None}})
    assert runner.todos[things_uuid]["deadline"] == ""
    assert runner.calls[-1][1].startswith("things:///update?auth-token=url-token-123&id=" + things_uuid)
    without_token: ThingsWriter = makeWriter(runner, token=None)
    with pytest.raises(SyncError) as caught:
        without_token.clearDeadline(things_uuid)
    assert "Things URLs" in caught.value.message


def testOnlyProbeItemsCanBeTrashed() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    real: str = writer.createInboxToDo("A real to-do")
    with pytest.raises(SyncError):
        writer.trashProbeToDo(real)
    probe: str = writer.createInboxToDo(PROBE_PREFIX + " throwaway")
    writer.trashProbeToDo(probe)
    assert runner.trashed == [probe]


def testNotesWithOddCharactersReadBackWhole() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    things_uuid: str = writer.createInboxToDo("Title\nwith a line break", "line one\nline two")
    read_back: Dict[str, str] = writer.readToDo(things_uuid)
    assert read_back["title"] == "Title\nwith a line break"
    assert read_back["notes"] == "line one\nline two"


# ---- the probe ------------------------------------------------------------------


def testProbePassesAndTouchesOnlyItsOwnToDo() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    bystander: str = writer.createInboxToDo("Bystander")
    before: Dict[str, str] = dict(runner.todos[bystander])
    report: Dict[str, Any] = WriteProbe(writer, sleeper=lambda seconds: None).run()
    assert report["passed"] is True
    assert [result["passed"] for result in report["results"]] == [True] * 9
    assert runner.trashed == [report["things_uuid"]]
    assert runner.todos[bystander] == before
    touched: List[str] = sorted({call[1] for call in runner.calls[1:] if call[0] not in ["create", "url"]})
    assert touched == [report["things_uuid"]]
    assert describeProbe(report)[-1] == "All Things writes work."


def testProbeReportsTheStepThatFailsAndStillCleansUp() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    writer: ThingsWriter = makeWriter(runner)
    runner.fail_script = "when"
    report: Dict[str, Any] = WriteProbe(writer, sleeper=lambda seconds: None).run()
    failed: List[str] = [result["step"] for result in report["results"] if not result["passed"]]
    assert report["passed"] is False
    assert failed == ["Set a When date"]
    assert runner.trashed == [report["things_uuid"]]
    assert describeProbe(report)[-1].startswith("Some Things writes do not work")


def testProbeStopsWhenItCannotCreate() -> None:
    runner: FakeScriptRunner = FakeScriptRunner()
    runner.fail_script = "create"
    report: Dict[str, Any] = WriteProbe(makeWriter(runner), sleeper=lambda seconds: None).run()
    assert report["passed"] is False
    assert len(report["results"]) == 1
    assert runner.trashed == []
