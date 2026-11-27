"""A stand-in for the ``launchctl`` command."""

from __future__ import annotations

from typing import List, Sequence, Tuple


class FakeLaunchctl:
    """Remembers whether the agent is loaded, like launchd would."""

    def __init__(self) -> None:
        self.loaded: bool = False
        self.commands: List[List[str]] = []
        self.fail_bootstrap: bool = False

    def run(self, arguments: Sequence[str]) -> Tuple[int, str, str]:
        self.commands.append(list(arguments))
        verb: str = arguments[1]
        if verb == "bootstrap":
            if self.fail_bootstrap:
                return 5, "", "Bootstrap failed: 5: Input/output error"
            self.loaded = True
            return 0, "", ""
        if verb == "bootout":
            was_loaded: bool = self.loaded
            self.loaded = False
            return (0, "", "") if was_loaded else (3, "", "No such process")
        if verb == "print":
            return (0, "state = waiting", "") if self.loaded else (113, "", "Could not find service")
        return 0, "", ""
