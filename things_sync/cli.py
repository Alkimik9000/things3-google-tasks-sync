"""Command line entry point: ``python -m things_sync <command>``."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Callable, Dict, List, Optional

from things_sync.app_services import AppServices
from things_sync.config.sync_config import BUCKET_LABELS, SyncConfig
from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.engine.sync_action import KIND_LABELS
from things_sync.sync_error import SyncError

SUMMARY_KEYS: List[str] = [
    "things_open",
    "in_scope",
    "google_total",
    "google_open",
    "links_active",
    "planned",
    "done",
    "failed",
    "remaining_actions",
    "converged",
    "review_waiting",
    "open_reviews",
]


def printLine(text: str = "") -> None:
    sys.stdout.write(text + "\n")


def printRun(run: Dict[str, Any], as_json: bool) -> None:
    """Show a finished run without printing any task titles."""
    if as_json:
        printLine(json.dumps(run, indent=2, ensure_ascii=False))
        return
    summary: Dict[str, Any] = run.get("summary", {})
    printLine("Run " + str(run.get("id")) + " (" + str(run.get("mode")) + "): " + str(run.get("status")))
    if run.get("error"):
        printLine("  " + str(run["error"]))
    for key in SUMMARY_KEYS:
        if key in summary:
            printLine("  " + key.replace("_", " ") + ": " + str(summary[key]))
    for kind, count in sorted(summary.get("by_kind", {}).items()):
        printLine("  " + KIND_LABELS.get(kind, kind) + ": " + str(count))
    for reason, count in sorted(summary.get("excluded", {}).items()):
        printLine("  not synced (" + reason.replace("_", " ") + "): " + str(count))
    for warning in summary.get("warnings", []):
        printLine("  warning: " + str(warning))


def skipScheduledRun(services: AppServices) -> bool:
    """A scheduled start that should not run exits quietly, without a run record."""
    from things_sync.scheduler.schedule_gate import scheduleSkipReason, trimLogFile
    from things_sync.utils import appFile, nowIso

    trimLogFile(appFile("logs", "schedule.log"))
    reason: str = scheduleSkipReason(services.config(), services.isRunLockHeld())
    if reason:
        printLine(nowIso() + " scheduled sync skipped: " + reason)
    return bool(reason)


def commandRun(services: AppServices, arguments: argparse.Namespace) -> int:
    if arguments.trigger == "schedule" and skipScheduledRun(services):
        return 0
    request: RunRequest = RunRequest(
        mode=MODE_APPLY if arguments.apply else MODE_DRY_RUN,
        trigger=arguments.trigger,
        confirmed_blocks=list(arguments.confirm or []),
    )
    run: Dict[str, Any] = services.runner().run(request)
    printRun(run, arguments.json)
    return 0 if run.get("status") == "ok" else 1


def commandLists(services: AppServices, arguments: argparse.Namespace) -> int:
    config: SyncConfig = services.config()
    bound: Dict[str, str] = {list_id: bucket for bucket, list_id in config.list_bindings.items() if list_id}
    for task_list in services.googleClient().listTaskLists():
        bucket: Optional[str] = bound.get(task_list["id"])
        suffix: str = ("   <- " + BUCKET_LABELS[bucket]) if bucket else ""
        printLine(task_list["title"] + suffix)
    return 0


def commandBind(services: AppServices, arguments: argparse.Namespace) -> int:
    from things_sync.google.list_binder import ListBinder

    config: SyncConfig = services.config()
    result: Dict[str, Any] = ListBinder(services.googleClient()).bind(config, arguments.create_missing)
    services.config_store.save(config)
    titles: Dict[str, str] = {task_list["id"]: task_list["title"] for task_list in result["lists"]}
    for bucket, list_id in result["bindings"].items():
        note: str = " (created)" if bucket in result["created"] else ""
        printLine(BUCKET_LABELS[bucket] + " -> " + titles.get(list_id, BUCKET_LABELS[bucket]) + note)
    for bucket in result["missing"]:
        printLine(BUCKET_LABELS[bucket] + " -> not bound (no Google list with that name)")
    return 0


def commandSignIn(services: AppServices, arguments: argparse.Namespace) -> int:
    services.googleAuth().signIn()
    printLine("Signed in to Google.")
    return 0


def commandSignOut(services: AppServices, arguments: argparse.Namespace) -> int:
    services.googleAuth().signOut()
    printLine("Signed out. The stored token was removed from the Keychain.")
    return 0


def commandDoctor(services: AppServices, arguments: argparse.Namespace) -> int:
    from things_sync.diagnostics.doctor import Doctor

    results: List[Dict[str, Any]] = Doctor(services).runAll()
    for result in results:
        printLine("[" + result["status"].upper() + "] " + result["title"] + ": " + result["detail"])
        if result.get("fix") and result["status"] != "ok":
            printLine("        fix: " + result["fix"])
    return 0 if all(result["status"] != "fail" for result in results) else 1


def commandProbe(services: AppServices, arguments: argparse.Namespace) -> int:
    """Exercise every Things write on one throwaway Inbox to-do, then trash that to-do."""
    from things_sync.diagnostics.write_probe import WriteProbe, describeProbe

    report: Dict[str, Any] = WriteProbe(services.thingsWriter()).run()
    for line in describeProbe(report):
        printLine(line)
    return 0 if report["passed"] else 1


def commandServe(services: AppServices, arguments: argparse.Namespace) -> int:
    from things_sync.server.server_launcher import ServerLauncher

    ServerLauncher(services).serveForever(arguments.port, not arguments.no_browser, arguments.announce)
    return 0


def commandMenuBar(services: AppServices, arguments: argparse.Namespace) -> int:
    from things_sync.menubar.menu_bar_app import MenuBarApp

    MenuBarApp(services).start()
    return 0


def commandInstallApp(services: AppServices, arguments: argparse.Namespace) -> int:
    from pathlib import Path

    from things_sync.mac.dock_app_builder import buildDockApp
    from things_sync.utils import repoRoot

    app_path: Path = buildDockApp(repoRoot())
    printLine("Installed " + str(app_path))
    printLine("It is in the Dock. Click it to open the control center.")
    return 0


def commandSchedule(services: AppServices, arguments: argparse.Namespace) -> int:
    from things_sync.scheduler.launch_agent import LaunchAgent

    agent: LaunchAgent = LaunchAgent()
    config: SyncConfig = services.config()
    if arguments.action == "install":
        agent.install(config.schedule_interval_minutes)
    elif arguments.action == "uninstall":
        agent.uninstall()
    if arguments.action != "status":
        config.schedule_enabled = arguments.action == "install"
        services.config_store.save(config)
    status: Dict[str, Any] = agent.status()
    printLine("schedule in settings: " + ("on" if config.schedule_enabled else "off"))
    printLine("launch agent installed: " + str(status["installed"]) + ", loaded: " + str(status["loaded"]))
    if status["interval_minutes"]:
        printLine("every " + str(status["interval_minutes"]) + " minutes")
    if status["last_exit_code"] is not None:
        printLine("last scheduled start exited with code " + str(status["last_exit_code"]))
    return 0


def buildParser() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="things_sync", description="Mirror Things 3 to Google Tasks, safely."
    )
    commands: Any = parser.add_subparsers(dest="command", required=True)
    run_parser: argparse.ArgumentParser = commands.add_parser("run", help="preview (default) or apply a sync")
    run_parser.add_argument("--apply", action="store_true", help="make the changes instead of previewing them")
    run_parser.add_argument("--confirm", action="append", help="accept a safety block by its code")
    run_parser.add_argument("--trigger", default="cli", choices=["cli", "manual", "schedule"])
    run_parser.add_argument("--json", action="store_true", help="print the full run record")
    commands.add_parser("lists", help="show Google task lists and their bindings")
    bind_parser: argparse.ArgumentParser = commands.add_parser("bind", help="bind Things lists to Google lists by name")
    bind_parser.add_argument("--create-missing", action="store_true")
    commands.add_parser("signin", help="sign in to Google in the browser")
    commands.add_parser("signout", help="forget the Google token")
    commands.add_parser("doctor", help="run the diagnostics checks")
    commands.add_parser("probe", help="test Things writes on one throwaway Inbox to-do, then trash it")
    serve_parser: argparse.ArgumentParser = commands.add_parser("serve", help="start the control center")
    serve_parser.add_argument("--port", type=int, default=0)
    serve_parser.add_argument("--no-browser", action="store_true")
    serve_parser.add_argument("--announce", action="store_true", help="print the sign-in link for the Dock app")
    commands.add_parser("menubar", help="start the menu-bar item (includes the control center)")
    commands.add_parser("install-app", help="build the Dock app and put it in the Dock")
    schedule_parser: argparse.ArgumentParser = commands.add_parser("schedule", help="manage the background schedule")
    schedule_parser.add_argument("action", choices=["install", "uninstall", "status"])
    return parser


HANDLERS: Dict[str, Callable[[AppServices, argparse.Namespace], int]] = {
    "run": commandRun,
    "lists": commandLists,
    "bind": commandBind,
    "signin": commandSignIn,
    "signout": commandSignOut,
    "doctor": commandDoctor,
    "probe": commandProbe,
    "serve": commandServe,
    "menubar": commandMenuBar,
    "install-app": commandInstallApp,
    "schedule": commandSchedule,
}


def main(argv: Optional[List[str]] = None) -> int:
    arguments: argparse.Namespace = buildParser().parse_args(argv)
    services: AppServices = AppServices()
    services.recoverInterruptedRuns()
    try:
        return HANDLERS[arguments.command](services, arguments)
    except SyncError as error:
        sys.stderr.write(error.message + "\n")
        return 2
