"""A stand-in for ``osascript`` that keeps one pretend to-do per id."""

from __future__ import annotations

from typing import Dict, List, Tuple

from things_sync.things.things_writer import FIELD_SEPARATOR, SCRIPTS


class FakeScriptRunner:
    """Recognises each script by identity and applies it to an in-memory to-do."""

    def __init__(self) -> None:
        self.todos: Dict[str, Dict[str, str]] = {}
        self.trashed: List[str] = []
        self.calls: List[List[str]] = []
        self.fail_script: str = ""
        self.names: Dict[str, str] = {script: name for name, script in SCRIPTS.items()}

    def __call__(self, script: str, arguments: List[str]) -> Tuple[int, str, str]:
        name: str = self.names[script]
        self.calls.append([name] + list(arguments))
        if name == self.fail_script:
            return 1, "", "execution error: Things3 got an error: Can\u2019t get to do id. (-1728)"
        return 0, self.handle(name, arguments) + "\n", ""

    def handle(self, name: str, arguments: List[str]) -> str:
        if name == "create":
            return self.create(arguments[0], arguments[1])
        todo: Dict[str, str] = self.todos[arguments[0]]
        if name == "complete":
            todo["status"] = "completed"
            return "completed"
        if name == "reopen":
            todo["status"] = "open"
            return "open"
        if name == "read":
            return FIELD_SEPARATOR.join([todo["status"], todo["deadline"], todo["when"], todo["title"], todo["notes"]])
        if name == "trash":
            self.trashed.append(arguments[0])
            return "ok"
        column: str = {"title": "title", "notes": "notes", "deadline": "deadline", "when": "when"}[name]
        todo[column] = arguments[1]
        return arguments[1] if name == "title" else "ok"

    def create(self, title: str, notes: str) -> str:
        things_uuid: str = "Probe" + str(len(self.todos) + 1)
        self.todos[things_uuid] = {"title": title, "notes": notes, "status": "open", "deadline": "", "when": ""}
        return things_uuid

    def openUrl(self, url: str) -> Tuple[int, str, str]:
        """The URL scheme is used only to clear a deadline."""
        self.calls.append(["url", url])
        things_uuid: str = url.split("&id=")[1].split("&")[0]
        self.todos[things_uuid]["deadline"] = ""
        return 0, "", ""
