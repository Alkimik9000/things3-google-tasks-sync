"""The background schedule (launchd agent, the gate for scheduled starts) and the menu-bar texts."""

from __future__ import annotations

import plistlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pytest

from tests.fakes.fake_launchctl import FakeLaunchctl
from tests.fakes.sync_world import SyncWorld
from things_sync import cli
from things_sync.config.sync_config import SyncConfig
from things_sync.menubar.menu_state import ICON_ATTENTION, ICON_BUSY, ICON_IDLE, describeMenu
from things_sync.scheduler.launch_agent import AGENT_LABEL, LaunchAgent, parseLastExitCode
from things_sync.scheduler.schedule_gate import scheduleSkipReason, trimLogFile
from things_sync.sync_error import SyncError
from things_sync.utils import repoRoot

PRINT_OUTPUT: str = """gui/501/com.things3googlesync.agent = {
	active count = 0
	path = /Users/someone/Library/LaunchAgents/com.things3googlesync.agent.plist
	state = not running
	runs = 4
	last exit code = 2
}"""


def makeAgent(tmp_path: Path, launchctl: FakeLaunchctl) -> LaunchAgent:
    return LaunchAgent(tmp_path / "LaunchAgents", launchctl.run, "/opt/venv/bin/python")


# ---- launch agent ---------------------------------------------------------------


def testPlistUsesAbsolutePathsForThisMachine(tmp_path: Path) -> None:
    """Regression: the old plists pointed at a folder that no longer existed, so launchd failed forever."""
    agent: LaunchAgent = makeAgent(tmp_path, FakeLaunchctl())
    plist: Dict[str, Any] = agent.buildPlist(15)
    assert plist["ProgramArguments"] == ["/opt/venv/bin/python", "-m", "things_sync", "run", "--apply", "--trigger", "schedule"]
    assert plist["WorkingDirectory"] == str(repoRoot())
    assert Path(plist["WorkingDirectory"]).is_dir()
    assert Path(plist["StandardOutPath"]).is_absolute()
    assert plist["StartInterval"] == 900
    assert plist["RunAtLoad"] is False
    assert "KeepAlive" not in plist


def testInstallWritesLoadsAndReportsStatus(tmp_path: Path) -> None:
    launchctl: FakeLaunchctl = FakeLaunchctl()
    agent: LaunchAgent = makeAgent(tmp_path, launchctl)
    assert agent.status() == {"installed": False, "loaded": False, "interval_minutes": None, "last_exit_code": None}
    agent.install(30)
    with open(agent.plistPath(), "rb") as plist_file:
        assert plistlib.load(plist_file)["Label"] == AGENT_LABEL
    status: Dict[str, Any] = agent.status()
    assert status["installed"] is True and status["loaded"] is True and status["interval_minutes"] == 30
    assert ["launchctl", "bootstrap", agent.domainTarget(), str(agent.plistPath())] in launchctl.commands


def testReinstallReplacesTheLoadedAgent(tmp_path: Path) -> None:
    launchctl: FakeLaunchctl = FakeLaunchctl()
    agent: LaunchAgent = makeAgent(tmp_path, launchctl)
    agent.install(15)
    agent.install(60)
    verbs: List[str] = [command[1] for command in launchctl.commands]
    assert verbs == ["bootout", "bootstrap", "bootout", "bootstrap"]
    assert agent.status()["interval_minutes"] == 60


def testUninstallUnloadsAndDeletes(tmp_path: Path) -> None:
    launchctl: FakeLaunchctl = FakeLaunchctl()
    agent: LaunchAgent = makeAgent(tmp_path, launchctl)
    agent.install(15)
    agent.uninstall()
    assert not agent.plistPath().exists()
    assert launchctl.loaded is False
    agent.uninstall()


def testLoadFailureIsReported(tmp_path: Path) -> None:
    launchctl: FakeLaunchctl = FakeLaunchctl()
    launchctl.fail_bootstrap = True
    with pytest.raises(SyncError) as caught:
        makeAgent(tmp_path, launchctl).install(15)
    assert "did not load the schedule" in caught.value.message


def testIntervalNeverGoesBelowFiveMinutes(tmp_path: Path) -> None:
    assert makeAgent(tmp_path, FakeLaunchctl()).buildPlist(1)["StartInterval"] == 300


def testLastExitCodeIsReadFromLaunchd() -> None:
    assert parseLastExitCode(PRINT_OUTPUT) == 2
    assert parseLastExitCode("\tlast exit code = (never exited)\n") is None
    assert parseLastExitCode("") is None


# ---- the gate for scheduled starts ----------------------------------------------


def scheduledConfig(**changes: Any) -> SyncConfig:
    config: SyncConfig = SyncConfig(list_bindings={"today": "list1"}, schedule_enabled=True)
    for name, value in changes.items():
        setattr(config, name, value)
    return config


def testScheduledStartRunsOnlyWhenEverythingAllowsIt() -> None:
    noon: datetime = datetime(2030, 1, 1, 12, 0)
    assert scheduleSkipReason(scheduledConfig(), False, noon) == ""
    assert "switched off" in scheduleSkipReason(scheduledConfig(schedule_enabled=False), False, noon)
    assert "bound" in scheduleSkipReason(scheduledConfig(list_bindings={}), False, noon)
    assert "already running" in scheduleSkipReason(scheduledConfig(), True, noon)


def testQuietHoursIncludingOvernight() -> None:
    overnight: SyncConfig = scheduledConfig(quiet_start="22:00", quiet_end="07:00")
    assert "quiet hours" in scheduleSkipReason(overnight, False, datetime(2030, 1, 1, 23, 30))
    assert "quiet hours" in scheduleSkipReason(overnight, False, datetime(2030, 1, 1, 6, 59))
    assert scheduleSkipReason(overnight, False, datetime(2030, 1, 1, 7, 0)) == ""
    daytime: SyncConfig = scheduledConfig(quiet_start="09:00", quiet_end="17:00")
    assert "quiet hours" in scheduleSkipReason(daytime, False, datetime(2030, 1, 1, 9, 0))
    assert scheduleSkipReason(daytime, False, datetime(2030, 1, 1, 17, 0)) == ""


def testScheduleLogIsKeptSmall(tmp_path: Path) -> None:
    log_path: Path = tmp_path / "schedule.log"
    log_path.write_text("".join("line " + str(number) + "\n" for number in range(20000)))
    assert trimLogFile(log_path, max_bytes=50000, kept_bytes=10000) is True
    kept: List[str] = log_path.read_text().splitlines()
    assert kept[-1] == "line 19999" and kept[0].startswith("line ") and log_path.stat().st_size <= 10000
    assert trimLogFile(log_path, max_bytes=50000, kept_bytes=10000) is False


def testScheduledCliStartIsSkippedQuietlyWhenScheduleIsOff(world: SyncWorld, capsys: Any) -> None:
    """A stale agent must not sync after the schedule was switched off."""
    world.things.addToDo("Task")
    services: Any = type("Services", (), {})()
    services.config = world.config_store.load
    services.isRunLockHeld = lambda: False
    services.runner = lambda: pytest.fail("a skipped scheduled start must not build a runner")
    arguments: Any = cli.buildParser().parse_args(["run", "--apply", "--trigger", "schedule"])
    assert cli.commandRun(services, arguments) == 0
    assert "scheduled sync skipped: the schedule is switched off" in capsys.readouterr().out
    assert world.store.listRuns() == []
    assert world.google.allOpenTitles() == []


def testScheduledCliStartRunsWhenAllowed(world: SyncWorld, capsys: Any) -> None:
    world.things.addToDo("Task")
    world.apply()
    world.things.addToDo("Second")
    world.configure(schedule_enabled=True)
    world.apply()
    world.things.addToDo("Third")
    services: Any = type("Services", (), {})()
    services.config = world.config_store.load
    services.isRunLockHeld = lambda: False
    services.runner = world.runner
    arguments: Any = cli.buildParser().parse_args(["run", "--apply", "--trigger", "schedule"])
    assert cli.commandRun(services, arguments) == 0
    assert world.google.allOpenTitles() == ["Second", "Task", "Third"]
    printed: str = capsys.readouterr().out
    assert "Task" not in printed and "Third" not in printed


# ---- menu-bar texts -------------------------------------------------------------


def readyStatus(**changes: Any) -> Dict[str, Any]:
    status: Dict[str, Any] = {
        "current_run": None,
        "next_step": "ready",
        "open_reviews": 0,
        "dry_run_default": True,
        "last_apply": {"status": "ok", "finished_at": "2030-01-01T10:00:00+00:00"},
        "schedule": {"enabled": False, "interval_minutes": 15},
    }
    status.update(changes)
    return status


def testMenuIsQuietWhenAllIsWell() -> None:
    texts: Dict[str, str] = describeMenu(readyStatus())
    assert texts["icon"] == ICON_IDLE
    assert texts["status"].startswith("In sync")
    assert texts["review"] == "Review: nothing waiting"
    assert texts["sync"] == "Sync Now (preview first)"
    assert texts["schedule"] == "Turn On Schedule"


def testMenuShowsAttentionOnlyForReviewsErrorsAndSetup() -> None:
    assert describeMenu(readyStatus(open_reviews=3))["icon"] == ICON_ATTENTION
    assert describeMenu(readyStatus(open_reviews=3))["review"] == "Review: 3 waiting"
    failed: Dict[str, str] = describeMenu(readyStatus(last_apply={"status": "failed", "finished_at": ""}))
    assert failed["icon"] == ICON_ATTENTION and failed["status"] == "Last sync failed"
    blocked: Dict[str, str] = describeMenu(readyStatus(last_apply={"status": "blocked", "finished_at": ""}))
    assert "safety check" in blocked["status"]
    setup: Dict[str, str] = describeMenu(readyStatus(next_step="sign_in", last_apply=None))
    assert setup["icon"] == ICON_ATTENTION and setup["status"] == "Sign in to Google"


def testMenuShowsProgressAndScheduleState() -> None:
    running: Dict[str, str] = describeMenu(readyStatus(current_run={"mode": "apply"}, open_reviews=2))
    assert running["icon"] == ICON_BUSY and running["status"].startswith("Syncing")
    scheduled: Dict[str, str] = describeMenu(
        readyStatus(dry_run_default=False, schedule={"enabled": True, "interval_minutes": 30})
    )
    assert scheduled["sync"] == "Sync Now"
    assert scheduled["schedule"] == "Pause Schedule (every 30 min)"


def testMenuSurvivesAnEmptyStatus() -> None:
    assert describeMenu({})["icon"] == ICON_ATTENTION
