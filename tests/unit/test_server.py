"""The control center API: access rules, runs, settings, review, maintenance."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterator, List

import pytest

from tests.fakes.fake_launchctl import FakeLaunchctl
from tests.fakes.fake_services import FakeServices
from tests.fakes.sync_world import SyncWorld
from things_sync.engine.run_lock import RunLock
from things_sync.scheduler.launch_agent import LaunchAgent
from things_sync.server.app_factory import createApp
from things_sync.server.run_routes import streamEvents
from things_sync.server.server_context import ServerContext
from things_sync.server.session_guard import COOKIE_NAME, SessionGuard
from things_sync.utils import appFile

PORT: int = 8765
BASE_URL: str = "http://127.0.0.1:" + str(PORT)


class Api:
    """A signed-in client plus the objects behind the server."""

    def __init__(self, world: SyncWorld, tmp_path: Path) -> None:
        self.world: SyncWorld = world
        self.services: FakeServices = FakeServices(world)
        self.launchctl: FakeLaunchctl = FakeLaunchctl()
        agent: LaunchAgent = LaunchAgent(tmp_path / "agents", self.launchctl.run, "/usr/bin/python3")
        self.opened_folders: List[Path] = []
        self.context: ServerContext = ServerContext(
            self.services, SessionGuard(tmp_path / "token"), agent, folder_opener=self.rememberFolder
        )
        self.context.guard.port = PORT
        self.client: Any = createApp(self.context).test_client()
        self.headers: Dict[str, str] = {"Authorization": "Bearer " + self.context.guard.token}

    def rememberFolder(self, folder: Path) -> bool:
        self.opened_folders.append(folder)
        return True

    def get(self, path: str, **options: Any) -> Any:
        return self.client.get(path, base_url=BASE_URL, headers=options.pop("headers", self.headers), **options)

    def send(self, method: str, path: str, body: Any = None, **options: Any) -> Any:
        headers: Dict[str, str] = options.pop("headers", self.headers)
        return self.client.open(path, method=method, base_url=BASE_URL, headers=headers, json=body or {}, **options)

    def post(self, path: str, body: Any = None, **options: Any) -> Any:
        return self.send("POST", path, body, **options)

    def runAndWait(self, mode: str, **body: Any) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"mode": mode}
        payload.update(body)
        response: Any = self.post("/api/runs", payload)
        assert response.status_code == 202, response.get_json()
        assert self.context.run_manager.waitUntilIdle(30)
        return self.get("/api/runs").get_json()["runs"][0]


@pytest.fixture
def api(world: SyncWorld, tmp_path: Path) -> Iterator[Api]:
    yield Api(world, tmp_path)


# ---- access rules -------------------------------------------------------------


def testApiRequiresTheSessionToken(api: Api) -> None:
    response: Any = api.get("/api/status", headers={})
    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "unauthorized"
    assert api.get("/api/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert api.get("/api/status").status_code == 200


def testOtherHostNamesAreRefused(api: Api) -> None:
    """A page on another domain that resolves to 127.0.0.1 must not reach the API."""
    response: Any = api.client.get("/api/status", base_url="http://evil.example:" + str(PORT), headers=api.headers)
    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "forbidden_host"


def testCrossSiteWritesAreRefused(api: Api) -> None:
    headers: Dict[str, str] = dict(api.headers)
    headers["Origin"] = "https://evil.example"
    assert api.post("/api/runs", {"mode": "apply"}, headers=headers).status_code == 403
    assert api.world.google.writes == []


def testWritesMustBeJson(api: Api) -> None:
    response: Any = api.client.post("/api/runs", base_url=BASE_URL, headers=api.headers, data="mode=apply")
    assert response.status_code == 415


def testEntryLinkSetsAPrivateCookie(api: Api) -> None:
    response: Any = api.client.get("/?token=" + api.context.guard.token, base_url=BASE_URL)
    assert response.status_code == 302
    cookie: str = response.headers["Set-Cookie"]
    assert COOKIE_NAME in cookie and "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert api.client.get("/api/status", base_url=BASE_URL).status_code == 200


def testHtmlWithoutTokenExplainsHowToOpen(api: Api) -> None:
    response: Any = api.client.get("/", base_url=BASE_URL)
    assert response.status_code == 401
    assert b"menu-bar" in response.data
    assert api.client.get("/?token=nope", base_url=BASE_URL).status_code == 401


def testSecurityHeaders(api: Api) -> None:
    response: Any = api.get("/api/status")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def testSessionTokenFileIsPrivate(api: Api) -> None:
    assert (api.context.guard.token_path.stat().st_mode & 0o777) == 0o600
    assert len(api.context.guard.token) >= 32


def testUnknownApiPathIsJson404(api: Api) -> None:
    response: Any = api.get("/api/nope")
    assert response.status_code == 404 and "error" in response.get_json()


# ---- status and runs ----------------------------------------------------------


def testStatusGuidesTheFirstSteps(api: Api) -> None:
    assert api.get("/api/status").get_json()["next_step"] == "first_sync"
    api.services.auth.signed_in = False
    assert api.get("/api/status").get_json()["next_step"] == "sign_in"
    api.services.auth.signed_in = True
    api.world.configure(list_bindings={})
    assert api.get("/api/status").get_json()["next_step"] == "bind_lists"


def testPreviewThenApplyThroughTheApi(api: Api) -> None:
    api.world.things.addToDo("From the API")
    preview: Dict[str, Any] = api.runAndWait("dry_run")
    assert preview["status"] == "ok" and api.world.google.writes == []
    detail: Dict[str, Any] = api.get("/api/runs/" + str(preview["id"])).get_json()
    assert [action["kind"] for action in detail["actions"]] == ["google_create"]
    applied: Dict[str, Any] = api.runAndWait("apply", expected_fingerprint=preview["plan_fingerprint"])
    assert applied["status"] == "ok"
    status: Dict[str, Any] = api.get("/api/status").get_json()
    assert status["links_active"] == 1 and status["next_step"] == "ready" and status["current_run"] is None


def testStartingWhileAnotherProcessSyncsIsReported(api: Api) -> None:
    with RunLock(appFile("run.lock")):
        api.post("/api/runs", {"mode": "dry_run"})
        api.context.run_manager.waitUntilIdle(10)
    jobs: Dict[str, Any] = api.get("/api/status").get_json()["jobs"]
    assert "already running" in jobs["start_error"]


def testUnknownModeIsRejected(api: Api) -> None:
    assert api.post("/api/runs", {"mode": "destroy"}).status_code == 400


def testLogsCanBeFilteredAndStreamed(api: Api) -> None:
    api.world.things.addToDo("Logged")
    run: Dict[str, Any] = api.runAndWait("apply")
    events: List[Dict[str, Any]] = api.get("/api/events?run_id=" + str(run["id"])).get_json()["events"]
    assert any("Logged" in event["message"] for event in events)
    assert api.get("/api/events?search=zzzz").get_json()["events"] == []
    chunks: List[str] = list(streamEvents(api.context, 0, 0.5))
    assert chunks[0].startswith(": connected")
    assert any("Create in Google: Logged" in chunk for chunk in chunks)
    assert all(chunk.endswith("\n\n") for chunk in chunks)


def testTaskTimeline(api: Api) -> None:
    todo: str = api.world.things.addToDo("Tracked")
    api.runAndWait("apply")
    api.world.things.setColumn(todo, "title", "Tracked again")
    api.runAndWait("apply")
    actions: List[Dict[str, Any]] = api.get("/api/tasks/timeline?things_uuid=" + todo).get_json()["actions"]
    assert [action["kind"] for action in actions] == ["google_update", "google_create"]


# ---- settings -----------------------------------------------------------------


def testSettingsRoundTripAndValidation(api: Api) -> None:
    payload: Dict[str, Any] = api.get("/api/config").get_json()
    assert payload["options"]["policy_choices"]["in_delete"] == ["queue", "ignore"]
    bad: Any = api.send("PUT", "/api/config", {"config": {"date_rule": "whenever", "max_removals": -1}})
    assert bad.status_code == 400
    assert sorted(bad.get_json()["error"]["fields"].keys()) == ["date_rule", "max_removals"]
    good: Any = api.send("PUT", "/api/config", {"config": {"date_rule": "when_only"}})
    assert good.status_code == 200
    assert api.services.config().date_rule == "when_only"


def testAutomaticDeletionPolicyCannotBeSaved(api: Api) -> None:
    policy: Dict[str, str] = dict(api.services.config().policy)
    policy["in_delete"] = "auto"
    assert api.send("PUT", "/api/config", {"config": {"policy": policy}}).status_code == 400
    assert api.services.config().policy["in_delete"] == "queue"


def testBindingToAMissingGoogleListIsRejected(api: Api) -> None:
    bindings: Dict[str, str] = dict(api.services.config().list_bindings)
    bindings["today"] = "does-not-exist"
    response: Any = api.send("PUT", "/api/config", {"config": {"list_bindings": bindings}})
    assert response.status_code == 400 and "list_bindings" in response.get_json()["error"]["fields"]


def testSettingsPreviewShowsImpactWithoutSaving(api: Api) -> None:
    area: str = api.world.things.addArea("Work")
    api.world.things.addToDo("Work item", area=area)
    api.world.things.addToDo("Home item")
    api.runAndWait("apply")
    proposal: Dict[str, Any] = {"area_filter_mode": "exclude", "area_filter_uuids": [area]}
    summary: Dict[str, Any] = api.post("/api/config/preview", {"config": proposal}).get_json()["summary"]
    assert summary["in_scope"] == 1 and summary["by_kind"] == {"google_remove": 1}
    assert api.services.config().area_filter_mode == "all"
    assert len(api.world.google.allOpenTitles()) == 2


def testSettingsPreviewRendersSampleTasksWithTheUnsavedMapping(api: Api) -> None:
    project: str = api.world.things.addProject("Garden")
    rich: str = api.world.things.addToDo("Plant the tree", when="2031-03-01", deadline="2031-03-09", project=project)
    api.world.things.addChecklistItem(rich, "Dig", done=True)
    api.world.things.addToDo("Plain one")
    payload: Dict[str, Any] = api.post("/api/config/preview", {"config": {"date_rule": "when_only"}}).get_json()
    assert "samples" not in payload["summary"]
    sample: Dict[str, Any] = payload["samples"][0]
    assert sample["title"] == "Plant the tree" and sample["due"] == "2031-03-01" and sample["date_source"] == "when"
    assert "Project: Garden" in sample["notes"] and "☑ Dig" in sample["notes"]
    assert [entry["title"] for entry in payload["samples"]] == ["Plant the tree", "Plain one"]
    off: Dict[str, Any] = api.post(
        "/api/config/preview", {"config": {"notes_context": False, "checklist_mode": "off"}}
    ).get_json()
    assert "Project: Garden" not in off["samples"][0]["notes"] and "Dig" not in off["samples"][0]["notes"]
    assert api.services.config().date_rule == "deadline_else_when"


def testPathsAreReportedWithoutSecrets(api: Api) -> None:
    payload: Dict[str, Any] = api.get("/api/paths").get_json()
    assert [folder["id"] for folder in payload["folders"]] == ["data", "logs", "backups"]
    assert payload["things_database"] == str(api.world.things.database_path)
    assert payload["things_urls_enabled"] is True
    assert "fixture-token" not in json.dumps(payload)
    assert payload["credentials_found"] is False


def testOnlyTheAppsOwnFoldersCanBeOpened(api: Api) -> None:
    assert api.post("/api/folders/open", {"folder": "logs"}).status_code == 200
    assert [folder.name for folder in api.opened_folders] == ["logs"]
    for attempt in ["/etc", "../..", "", "config"]:
        assert api.post("/api/folders/open", {"folder": attempt}).status_code == 400
    assert len(api.opened_folders) == 1


def testInboxWarningWhenCaptureWouldLoseTheGoogleTask(api: Api) -> None:
    bindings: Dict[str, str] = dict(api.services.config().list_bindings)
    bindings["inbox"] = ""
    payload: Dict[str, Any] = api.send("PUT", "/api/config", {"config": {"list_bindings": bindings}}).get_json()
    assert any("Inbox is not bound" in warning for warning in payload["warnings"])


def testScheduleSwitchInstallsAndRemovesTheAgent(api: Api) -> None:
    api.send("PUT", "/api/config", {"config": {"schedule_enabled": True, "schedule_interval_minutes": 20}})
    status: Dict[str, Any] = api.get("/api/status").get_json()["schedule"]
    assert status["agent"] == {"installed": True, "loaded": True, "interval_minutes": 20, "last_exit_code": None}
    api.send("PUT", "/api/config", {"config": {"schedule_enabled": False}})
    assert api.get("/api/status").get_json()["schedule"]["agent"]["installed"] is False


def testScheduleIsNotSavedAsOnWhenMacosRefusesIt(api: Api) -> None:
    api.launchctl.fail_bootstrap = True
    response: Any = api.send("PUT", "/api/config", {"config": {"schedule_enabled": True}})
    assert response.status_code == 409
    assert api.services.config().schedule_enabled is False


def testGoogleListsBindAndStructure(api: Api) -> None:
    assert len(api.get("/api/google/lists").get_json()["lists"]) == 5
    assert api.post("/api/google/lists", {"title": ""}).status_code == 400
    assert api.post("/api/google/lists", {"title": "Errands"}).get_json()["list"]["title"] == "Errands"
    api.world.things.addArea("Home")
    assert api.get("/api/things/structure").get_json()["areas"][0]["title"] == "Home"
    api.world.configure(list_bindings={})
    bound: Dict[str, Any] = api.post("/api/google/bind", {"create_missing": False}).get_json()
    assert len(bound["config"]["list_bindings"]) == 5


def testSignInAndOut(api: Api) -> None:
    api.post("/api/google/signout")
    assert api.get("/api/status").get_json()["google"]["signed_in"] is False
    assert api.post("/api/google/signin").get_json()["started"] is True
    api.context.run_manager.sign_in_thread.join(5)
    assert api.get("/api/status").get_json()["google"]["signed_in"] is True


def testTranslatorKeyIsStoredInTheVaultOnly(api: Api) -> None:
    response: Dict[str, Any] = api.send("PUT", "/api/translator/key", {"key": "sk-testkey123456"}).get_json()
    assert response == {"translator_configured": True}
    assert "sk-testkey123456" not in api.services.config_store.config_path.read_text()


# ---- review -------------------------------------------------------------------


def testReviewQueueBulkDecisions(api: Api) -> None:
    api.world.things.addToDo("Mine")
    keep: str = api.world.google.addOnPhone(api.world.lists["anytime"], "Keep me")
    drop: str = api.world.google.addOnPhone(api.world.lists["anytime"], "Drop me")
    take: str = api.world.google.addOnPhone(api.world.lists["anytime"], "Take me")
    api.runAndWait("apply")
    listing: Dict[str, Any] = api.get("/api/review").get_json()
    by_google_id: Dict[str, int] = {item["google_id"]: item["id"] for item in listing["items"]}
    assert listing["choices"]["leftover"] == ["capture", "keep_google", "delete_google"]
    assert api.post("/api/review/resolve", {"ids": [by_google_id[keep]], "choice": "keep_google"}).get_json()["failed"] == []
    assert api.post("/api/review/resolve", {"ids": [by_google_id[drop]], "choice": "delete_google"}).get_json()["failed"] == []
    assert api.post("/api/review/resolve", {"ids": [by_google_id[take]], "choice": "capture"}).get_json()["failed"] == []
    assert api.get("/api/review").get_json()["items"] == []
    assert api.world.writer.calls == [["create", "Take me", "", None, None]]
    assert "Drop me" not in api.world.google.allOpenTitles()
    api.runAndWait("apply")
    assert sorted(api.world.google.allOpenTitles()) == ["Keep me", "Mine", "Take me"]
    assert api.world.plan().actions == []


def testReviewRejectsChoicesThatDoNotFit(api: Api) -> None:
    api.world.things.addToDo("Mine")
    api.world.google.addOnPhone(api.world.lists["anytime"], "Leftover")
    api.runAndWait("apply")
    item_id: int = api.get("/api/review").get_json()["items"][0]["id"]
    result: Dict[str, Any] = api.post("/api/review/resolve", {"ids": [item_id], "choice": "accept_google"}).get_json()
    assert result["resolved"] == [] and len(result["failed"]) == 1
    assert api.post("/api/review/resolve", {"ids": [], "choice": "capture"}).status_code == 400
    assert api.post("/api/review/resolve", {"ids": [item_id], "choice": "cancel_in_things"}).status_code == 400


# ---- maintenance --------------------------------------------------------------


def testResetNeedsTheConfirmationWord(api: Api) -> None:
    api.world.things.addToDo("One")
    api.runAndWait("apply")
    assert api.post("/api/state/reset", {"confirm": "yes"}).status_code == 400
    assert api.world.store.countLinks() == 1
    backup: str = api.post("/api/state/reset", {"confirm": "RESET"}).get_json()["backup"]
    assert api.world.store.countLinks() == 0
    assert api.post("/api/state/restore", {"name": backup}).status_code == 200
    assert api.world.store.countLinks() == 1
    assert api.post("/api/state/restore", {"name": "missing.sqlite"}).status_code == 404


def testStateCannotBeResetDuringASync(api: Api) -> None:
    with RunLock(appFile("run.lock")):
        assert api.post("/api/state/reset", {"confirm": "RESET"}).status_code == 409


def testExportMasksSecrets(api: Api) -> None:
    api.world.store.addEvent("error", "failed opening things:///update?auth-token=TOPSECRET&id=1")
    text: str = api.get("/api/logs/export").get_data(as_text=True)
    assert "TOPSECRET" not in text and "auth-token=<redacted>" in text
    assert api.context.guard.token not in text


def testDiagnosticsRunAndAreRemembered(api: Api) -> None:
    results: List[Dict[str, Any]] = api.post("/api/diagnostics/run").get_json()["results"]
    by_id: Dict[str, str] = {result["id"]: result["status"] for result in results}
    assert by_id["things_database"] == "ok" and by_id["google_account"] == "ok" and by_id["bindings"] == "ok"
    assert all(result["status"] in ["ok", "warn", "fail"] for result in results)
    assert len(api.get("/api/diagnostics").get_json()["results"]) == len(results)
