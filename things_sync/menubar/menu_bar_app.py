"""The menu-bar item: status at a glance, and the control center one click away."""

from __future__ import annotations

import webbrowser
from typing import Any, Callable, Dict, Optional

import rumps

from things_sync.config.sync_config import SyncConfig
from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.menubar.menu_state import ICON_ATTENTION, ICON_IDLE, describeMenu
from things_sync.server.server_context import ServerContext
from things_sync.server.server_launcher import ServerLauncher
from things_sync.server.status_builder import buildStatus
from things_sync.sync_error import SyncError
from things_sync.utils import notifyUser

REFRESH_SECONDS: int = 5
APP_NAME: str = "Things Sync"


class MenuBarApp:
    """Hosts the control center in this process and shows its status in the menu bar."""

    def __init__(self, services: Any, launcher: Optional[ServerLauncher] = None) -> None:
        self.services: Any = services
        self.launcher: ServerLauncher = launcher or ServerLauncher(services)
        self.context: ServerContext = self.launcher.context
        self.app: rumps.App = rumps.App(APP_NAME, title=ICON_IDLE, quit_button=None)
        self.status_item: rumps.MenuItem = rumps.MenuItem("Starting\u2026")
        self.review_item: rumps.MenuItem = rumps.MenuItem("Review", callback=self.openReview)
        self.sync_item: rumps.MenuItem = rumps.MenuItem("Sync Now", callback=self.syncNow)
        self.schedule_item: rumps.MenuItem = rumps.MenuItem("Schedule", callback=self.toggleSchedule)
        self.timer: rumps.Timer = rumps.Timer(self.refresh, REFRESH_SECONDS)

    # ---- start ----------------------------------------------------------------

    def start(self) -> None:
        """Serve the control center in the background and run the menu until Quit."""
        self.launcher.startInThread()
        self.app.menu = [
            self.status_item,
            self.review_item,
            rumps.separator,
            rumps.MenuItem("Open Control Center", callback=self.openControlCenter),
            rumps.MenuItem("Preview Changes", callback=self.previewChanges),
            self.sync_item,
            rumps.separator,
            self.schedule_item,
            rumps.separator,
            rumps.MenuItem("Quit Things Sync", callback=self.quitApp),
        ]
        self.hideDockIcon()
        self.refresh(None)
        self.timer.start()
        self.app.run()

    def hideDockIcon(self) -> None:
        """A menu-bar item needs no Dock icon; ignore the request if AppKit is unavailable."""
        try:
            import AppKit

            AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
        except Exception:
            return

    # ---- keeping the menu current ---------------------------------------------

    def refresh(self, sender: Any) -> None:
        try:
            texts: Dict[str, str] = describeMenu(buildStatus(self.context))
        except Exception as error:
            self.app.title = ICON_ATTENTION
            self.status_item.title = "Status unavailable (" + type(error).__name__ + ")"
            return
        self.app.title = texts["icon"]
        self.status_item.title = texts["status"]
        self.review_item.title = texts["review"]
        self.sync_item.title = texts["sync"]
        self.schedule_item.title = texts["schedule"]

    # ---- menu actions ---------------------------------------------------------

    def openPage(self, page: str) -> None:
        webbrowser.open(self.launcher.url() + "#" + page)

    def openControlCenter(self, sender: Any) -> None:
        self.openPage("dashboard")

    def openReview(self, sender: Any) -> None:
        self.openPage("review")

    def attempt(self, action: Callable[[], None]) -> bool:
        """Run a menu action; a refusal becomes a notification instead of a crash."""
        try:
            action()
        except SyncError as error:
            notifyUser(APP_NAME, error.message)
            return False
        finally:
            self.refresh(None)
        return True

    def startRun(self, mode: str) -> None:
        self.context.run_manager.start(RunRequest(mode=mode, trigger="manual"))

    def previewChanges(self, sender: Any) -> None:
        if self.attempt(lambda: self.startRun(MODE_DRY_RUN)):
            self.openPage("preview")

    def syncNow(self, sender: Any) -> None:
        """With 'Always preview first' on, this prepares a preview instead of writing."""
        if self.services.config().dry_run_default:
            self.previewChanges(sender)
            return
        self.attempt(lambda: self.startRun(MODE_APPLY))

    def switchSchedule(self) -> None:
        config: SyncConfig = self.services.config()
        config.schedule_enabled = not config.schedule_enabled
        if config.schedule_enabled:
            self.context.launch_agent.install(config.schedule_interval_minutes)
        else:
            self.context.launch_agent.uninstall()
        self.services.config_store.save(config)
        self.context.scheduleStatus(fresh=True)
        self.services.store.addEvent("info", "Schedule turned " + ("on" if config.schedule_enabled else "off") + " from the menu bar.")

    def toggleSchedule(self, sender: Any) -> None:
        self.attempt(self.switchSchedule)

    def quitApp(self, sender: Any) -> None:
        """Let a running sync finish its current change before the process ends."""
        self.context.run_manager.cancel()
        self.context.run_manager.waitUntilIdle(30.0)
        self.launcher.stop()
        rumps.quit_application()
