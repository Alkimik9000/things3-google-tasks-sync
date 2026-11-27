"""How a Things to-do becomes Google task content."""

from __future__ import annotations

from typing import Any, Dict

from things_sync.config.sync_config import SyncConfig
from things_sync.engine.field_mapper import (
    NOTES_LIMIT,
    NOTES_MARKER,
    SEPARATOR,
    TITLE_LIMIT,
    chooseDue,
    composeContent,
    extractFooterUuid,
    extractUserNotes,
    makeFooter,
)
from things_sync.engine.scope_filter import exclusionReason
from things_sync.things.things_task import ThingsTask
from things_sync.utils import redactSecrets, unitLength

UUID: str = "AbCdEf1234567890XyZ"


def makeTask(**values: Any) -> ThingsTask:
    return ThingsTask(uuid=UUID, **values)


def testFooterRoundTrip() -> None:
    mapped: Dict[str, Any] = composeContent(makeTask(title="x", notes="hello"), SyncConfig())
    assert mapped["notes"].endswith(makeFooter(UUID))
    assert extractFooterUuid(mapped["notes"]) == UUID
    assert extractUserNotes(mapped["notes"]) == "hello"


def testUserNotesSurviveWhenSeparatorIsDeleted() -> None:
    assert extractUserNotes("my words\n" + makeFooter(UUID)) == "my words"
    assert extractUserNotes(None) == ""


def testDeadlineWinsOverWhenByDefault() -> None:
    task: ThingsTask = makeTask(title="x", when_date="2026-01-05", deadline="2026-01-20")
    assert chooseDue(task, "deadline_else_when") == ("2026-01-20", "deadline")
    assert chooseDue(task, "when_only") == ("2026-01-05", "when")
    assert chooseDue(task, "none") == (None, "")
    assert chooseDue(makeTask(title="x", when_date="2026-01-05"), "deadline_only") == (None, "")


def testBothDatesAreSpelledOutInNotes() -> None:
    task: ThingsTask = makeTask(title="x", when_date="2026-01-05", deadline="2026-01-20")
    assert "When: 2026-01-05 · Deadline: 2026-01-20" in composeContent(task, SyncConfig())["notes"]


def testSentinelDateIsNeverSent() -> None:
    task: ThingsTask = makeTask(title="x", when_date="4001-01-01")
    assert composeContent(task, SyncConfig())["due"] is None


def testContextAndChecklistAppearBelowSeparator() -> None:
    task: ThingsTask = makeTask(
        title="x",
        notes="body",
        project_title="Trip",
        heading_title="Packing",
        area_title="Family",
        tags=["a", "b"],
        reminder_time="09:30",
        checklist=[{"title": "socks", "done": True}, {"title": "charger", "done": False}],
    )
    notes: str = composeContent(task, SyncConfig())["notes"]
    head, tail = notes.split(SEPARATOR)
    assert head.strip() == "body"
    for expected in ["Project: Trip › Packing", "Area: Family", "Tags: a, b", "Reminder: 09:30", "☑ socks", "☐ charger"]:
        assert expected in tail


def testContextCanBeSwitchedOff() -> None:
    task: ThingsTask = makeTask(title="x", project_title="Trip", checklist=[{"title": "socks", "done": False}])
    notes: str = composeContent(task, SyncConfig(notes_context=False, checklist_mode="off"))["notes"]
    assert "Project:" not in notes and "socks" not in notes
    assert extractFooterUuid(notes) == UUID


def testLongNotesAreShortenedNotDropped() -> None:
    """Regression: a 13,000-character note used to make the whole export fail."""
    task: ThingsTask = makeTask(title="x", notes="א" * 13473)
    notes: str = composeContent(task, SyncConfig())["notes"]
    assert unitLength(notes) <= NOTES_LIMIT
    assert NOTES_MARKER in notes
    assert extractFooterUuid(notes) == UUID


def testEmojiCountAsTwoUnitsWhenShortening() -> None:
    task: ThingsTask = makeTask(title="📍" * 2000)
    title: str = composeContent(task, SyncConfig())["title"]
    assert unitLength(title) <= TITLE_LIMIT


def testHebrewAndEmojiTitlesAreUnchanged() -> None:
    title: str = "🛒📍 קנה מגנים מקצועיים"
    assert composeContent(makeTask(title=title), SyncConfig())["title"] == title


def testEmptyTitleGetsPlaceholder() -> None:
    assert composeContent(makeTask(title="  "), SyncConfig())["title"] == "(untitled)"


def testMappingIsDeterministic() -> None:
    task: ThingsTask = makeTask(title="x", notes="n", tags=["b", "a"])
    assert composeContent(task, SyncConfig()) == composeContent(task, SyncConfig())


# ---- scope --------------------------------------------------------------------


def boundConfig(**values: Any) -> SyncConfig:
    return SyncConfig(list_bindings={"anytime": "L1", "today": "L2"}, **values)


def testScopeExcludesTemplatesInactiveParentsAndUnboundLists() -> None:
    assert exclusionReason(makeTask(is_repeating_template=True), boundConfig()) == "repeating_template"
    assert exclusionReason(makeTask(parent_inactive=True), boundConfig()) == "inactive_project"
    assert exclusionReason(makeTask(bucket="someday"), boundConfig()) == "list_not_synced"
    assert exclusionReason(makeTask(bucket="anytime"), boundConfig()) == ""


def testAreaProjectAndTagFilters() -> None:
    work: ThingsTask = makeTask(area_uuid="work", project_uuid="p1", tags=["deep"])
    assert exclusionReason(work, boundConfig(area_filter_mode="exclude", area_filter_uuids=["work"])) == "area_filtered"
    assert exclusionReason(work, boundConfig(area_filter_mode="include", area_filter_uuids=["home"])) == "area_filtered"
    assert exclusionReason(work, boundConfig(area_filter_mode="include", area_filter_uuids=["work"])) == ""
    assert exclusionReason(work, boundConfig(project_filter_mode="exclude", project_filter_uuids=["p1"])) == "project_filtered"
    assert exclusionReason(work, boundConfig(tag_filter_mode="include", tag_filter_titles=["phone"])) == "tag_filtered"
    assert exclusionReason(makeTask(), boundConfig(tag_filter_mode="include", tag_filter_titles=["phone"])) == "tag_filtered"


# ---- secrets ------------------------------------------------------------------


def testSecretsAreRedacted() -> None:
    text: str = 'things:///update?auth-token=SECRET123&id=1 {"refresh_token": "abc"} Bearer ya29.xyz sk-abcdefghijkl'
    cleaned: str = redactSecrets(text)
    for secret in ["SECRET123", '"abc"', "ya29.xyz", "abcdefghijkl"]:
        assert secret not in cleaned
