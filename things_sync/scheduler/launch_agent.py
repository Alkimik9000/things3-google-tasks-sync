"""Installs and removes the background schedule (a per-user launchd agent)."""

from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from things_sync.sync_error import SyncError
from things_sync.utils import appFile, repoRoot, runProcess

AGENT_LABEL: str = "com.things3googlesync.agent"


def runCommand(arguments: Sequence[str]) -> Tuple[int, str, str]:
    return runProcess(arguments, timeout_seconds=30)


def parseLastExitCode(print_output: str) -> Optional[int]:
    """Read ``last exit code = N`` from ``launchctl print``; None when it has never run."""
    for line in print_output.splitlines():
        name, _, value = line.strip().partition(" = ")
        if name == "last exit code":
            return int(value) if value.lstrip("-").isdigit() else None
    return None


class LaunchAgent:
    """The plist is generated with absolute paths for this machine; nothing is hard-coded."""

    def __init__(
        self,
        agents_dir: Optional[Path] = None,
        process_runner: Callable[[Sequence[str]], Tuple[int, str, str]] = runCommand,
        python_path: Optional[str] = None,
    ) -> None:
        self.agents_dir: Path = agents_dir or (Path.home() / "Library" / "LaunchAgents")
        self.process_runner: Callable[[Sequence[str]], Tuple[int, str, str]] = process_runner
        self.python_path: str = python_path or sys.executable

    def plistPath(self) -> Path:
        return self.agents_dir / (AGENT_LABEL + ".plist")

    def domainTarget(self) -> str:
        return "gui/" + str(os.getuid())

    def serviceTarget(self) -> str:
        return self.domainTarget() + "/" + AGENT_LABEL

    def buildPlist(self, interval_minutes: int) -> Dict[str, Any]:
        """Scheduled runs apply changes only for settings already applied by hand (see the runner)."""
        log_path: str = str(appFile("logs", "schedule.log"))
        arguments: List[str] = [self.python_path, "-m", "things_sync", "run", "--apply", "--trigger", "schedule"]
        return {
            "Label": AGENT_LABEL,
            "ProgramArguments": arguments,
            "WorkingDirectory": str(repoRoot()),
            "StartInterval": max(5, int(interval_minutes)) * 60,
            "RunAtLoad": False,
            "ProcessType": "Background",
            "StandardOutPath": log_path,
            "StandardErrorPath": log_path,
            "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"},
        }

    def install(self, interval_minutes: int) -> None:
        """Write the plist and load it, replacing an earlier version."""
        self.unload()
        self.agents_dir.mkdir(parents=True, exist_ok=True)
        with open(self.plistPath(), "wb") as plist_file:
            plistlib.dump(self.buildPlist(interval_minutes), plist_file)
        exit_code, _, error_text = self.process_runner(["launchctl", "bootstrap", self.domainTarget(), str(self.plistPath())])
        if exit_code != 0:
            raise SyncError("blocked", "macOS did not load the schedule: " + (error_text.strip() or str(exit_code)))

    def unload(self) -> None:
        self.process_runner(["launchctl", "bootout", self.serviceTarget()])

    def uninstall(self) -> None:
        """Unload the agent and delete its plist."""
        self.unload()
        if self.plistPath().exists():
            self.plistPath().unlink()

    def isLoaded(self) -> bool:
        exit_code, _, _ = self.process_runner(["launchctl", "print", self.serviceTarget()])
        return exit_code == 0

    def readInterval(self) -> Optional[int]:
        """The interval written in the plist, or None when it is missing or unreadable."""
        try:
            with open(self.plistPath(), "rb") as plist_file:
                return int(plistlib.load(plist_file).get("StartInterval", 0) / 60)
        except (OSError, ValueError, plistlib.InvalidFileException):
            return None

    def status(self) -> Dict[str, Any]:
        """What launchd knows: installed, loaded, interval and how the last scheduled start ended."""
        exit_code, output, _ = self.process_runner(["launchctl", "print", self.serviceTarget()])
        loaded: bool = exit_code == 0
        return {
            "installed": self.plistPath().exists(),
            "loaded": loaded,
            "interval_minutes": self.readInterval() if self.plistPath().exists() else None,
            "last_exit_code": parseLastExitCode(output) if loaded else None,
        }
