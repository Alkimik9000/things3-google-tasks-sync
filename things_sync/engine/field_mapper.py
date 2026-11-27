"""Translation of a Things to-do into the content of a Google task, and back."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from things_sync.config.sync_config import SyncConfig
from things_sync.things.things_date_codec import isSentinelDate
from things_sync.things.things_task import ThingsTask
from things_sync.utils import normaliseText, truncateToUnits, unitLength

TITLE_LIMIT: int = 1024
NOTES_LIMIT: int = 8192
SEPARATOR: str = "— Things —"
UNTITLED: str = "(untitled)"
TITLE_MARKER: str = "…"
NOTES_MARKER: str = "\n… (shortened; the full note is in Things)"
TAIL_MARKER: str = "\n… (shortened)"
TAIL_BUDGET: int = 4000
FOOTER_PATTERN: "re.Pattern[str]" = re.compile(r"\[things:([A-Za-z0-9_\-]{6,64})\]")
ITEM_FOOTER_PATTERN: "re.Pattern[str]" = re.compile(r"\[things-item:([A-Za-z0-9_\-]{6,64})\]")
CONTENT_FIELDS: List[str] = ["title", "notes", "due"]


def makeFooter(things_uuid: str) -> str:
    """The identity marker that lets a Google task be re-linked without stored state."""
    return "[things:" + things_uuid + "]"


def extractFooterUuid(notes: Optional[str]) -> Optional[str]:
    """Return the Things id recorded in a Google task's notes, if any."""
    matches: List[str] = FOOTER_PATTERN.findall(notes or "")
    return matches[-1] if matches else None


def makeItemFooter(item_uuid: str) -> str:
    """The marker on a Google subtask that mirrors one Things checklist item."""
    return "[things-item:" + item_uuid + "]"


def extractItemUuid(notes: Optional[str]) -> Optional[str]:
    """Return the checklist item id recorded in a Google subtask's notes, if any."""
    matches: List[str] = ITEM_FOOTER_PATTERN.findall(notes or "")
    return matches[-1] if matches else None


def composeItemTitle(title: str) -> str:
    """One checklist item as a Google subtask title: a single line within Google's limit."""
    single_line: str = " ".join(normaliseText(title).split())
    shortened, _ = truncateToUnits(single_line, TITLE_LIMIT, TITLE_MARKER)
    return shortened


def extractUserNotes(notes: Optional[str]) -> str:
    """Return the part of Google notes the user owns (above the Things section)."""
    lines: List[str] = normaliseText(notes).split("\n")
    kept: List[str] = []
    for line in lines:
        if line.strip() == SEPARATOR:
            break
        kept.append(line)
    without_footer: List[str] = [line for line in kept if not FOOTER_PATTERN.fullmatch(line.strip())]
    return "\n".join(without_footer).strip()


def chooseDue(task: ThingsTask, date_rule: str) -> Tuple[Optional[str], str]:
    """Pick the single date Google can hold and say which Things field it came from."""
    deadline: Optional[str] = None if isSentinelDate(task.deadline) else task.deadline
    when_date: Optional[str] = None if isSentinelDate(task.when_date) else task.when_date
    if date_rule in ["deadline_else_when", "deadline_only"] and deadline:
        return deadline, "deadline"
    if date_rule in ["deadline_else_when", "when_only"] and when_date:
        return when_date, "when"
    return None, ""


def contextLines(task: ThingsTask) -> List[str]:
    """Describe where the to-do lives in Things, since Google has no such fields."""
    lines: List[str] = []
    if task.project_title:
        heading_part: str = (" › " + task.heading_title) if task.heading_title else ""
        lines.append("Project: " + task.project_title + heading_part)
    if task.area_title:
        lines.append("Area: " + task.area_title)
    if task.tags:
        lines.append("Tags: " + ", ".join(task.tags))
    if task.when_date and task.deadline and not isSentinelDate(task.when_date):
        lines.append("When: " + task.when_date + " · Deadline: " + task.deadline)
    if task.reminder_time:
        lines.append("Reminder: " + task.reminder_time)
    return lines


def checklistLines(task: ThingsTask) -> List[str]:
    return [("☑ " if item.get("done") else "☐ ") + str(item.get("title", "")) for item in task.checklist]


def composeTail(task: ThingsTask, config: SyncConfig) -> str:
    """Build the generated section below the user's notes; the footer always survives."""
    lines: List[str] = [SEPARATOR]
    if config.notes_context:
        lines.extend(contextLines(task))
    if config.checklist_mode == "notes":
        lines.extend(checklistLines(task))
    body, _ = truncateToUnits("\n".join(lines), TAIL_BUDGET, TAIL_MARKER)
    return body + "\n" + makeFooter(task.uuid)


def composeNotes(task: ThingsTask, config: SyncConfig) -> str:
    """User notes first, then the generated section; long notes are shortened, never dropped."""
    tail: str = composeTail(task, config)
    user_notes: str = normaliseText(task.notes)
    if not user_notes:
        return tail
    budget: int = NOTES_LIMIT - unitLength(tail) - 2
    shortened, _ = truncateToUnits(user_notes, budget, NOTES_MARKER)
    return shortened + "\n\n" + tail


def composeTitle(task: ThingsTask) -> str:
    title: str = " ".join(normaliseText(task.title).split("\n")) or UNTITLED
    shortened, _ = truncateToUnits(title, TITLE_LIMIT, TITLE_MARKER)
    return shortened


def composeContent(task: ThingsTask, config: SyncConfig) -> Dict[str, Any]:
    """Return ``{title, notes, due, date_source}`` for one to-do."""
    due, date_source = chooseDue(task, config.date_rule)
    return {"title": composeTitle(task), "notes": composeNotes(task, config), "due": due, "date_source": date_source}


def contentOnly(mapped: Dict[str, Any]) -> Dict[str, Any]:
    """Drop bookkeeping keys, leaving only what is sent to Google."""
    return {name: mapped.get(name) for name in CONTENT_FIELDS}


def changedFields(new_content: Dict[str, Any], old_content: Dict[str, Any]) -> List[str]:
    """Return the content fields whose values differ."""
    return [name for name in CONTENT_FIELDS if new_content.get(name) != old_content.get(name)]


def wasShortened(task: ThingsTask, mapped: Dict[str, Any]) -> bool:
    """Tell whether title or notes had to be cut to fit Google's limits."""
    return NOTES_MARKER in mapped["notes"] or (mapped["title"].endswith(TITLE_MARKER) and mapped["title"] != task.title)
