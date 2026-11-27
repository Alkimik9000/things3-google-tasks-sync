"""State store, settings validation and list binding."""

from __future__ import annotations

import stat
from pathlib import Path
from typing import Any, Dict, List

import pytest

from tests.fakes.sync_world import SyncWorld
from things_sync.config.config_store import ConfigStore
from things_sync.config.config_validator import ConfigValidator
from things_sync.config.sync_config import SyncConfig, configFromDict
from things_sync.engine.sync_action import REVIEW, SyncAction
from things_sync.google.list_binder import ListBinder
from things_sync.store.state_store import StateStore
from things_sync.store.sync_link import SyncLink
from things_sync.sync_error import SyncError


def makeStore(tmp_path: Path) -> StateStore:
    return StateStore(tmp_path / "state" / "state.sqlite")


def reviewAction(fingerprint: str) -> SyncAction:
    return SyncAction(kind=REVIEW, title="t", payload={"review_kind": "leftover", "fingerprint": fingerprint, "detail": {}})


def testStateFileIsPrivate(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    assert stat.S_IMODE(store.database_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.database_path.parent.stat().st_mode) == 0o700


def testLinksRoundTrip(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    store.saveLink(SyncLink("t1", "g1", "l1", sent={"title": "א"}, echo={"title": "א"}, date_source="when"))
    link: Any = store.getLink("t1")
    assert link.sent == {"title": "א"} and link.date_source == "when" and link.isActive()
    store.closeLink("t1", "out_complete")
    assert store.getLink("t1").state == "closed"
    assert store.getLinkByGoogleId("g1").things_uuid == "t1"
    assert store.countLinks() == 0


def testReviewItemsAreRecordedOncePerSituation(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    assert store.addReviewItem(reviewAction("leftover:1"), 1) is True
    assert store.addReviewItem(reviewAction("leftover:1"), 2) is False
    assert store.countOpenReviews() == 1
    store.resolveReviewItem(store.listReviewItems()[0]["id"], "keep")
    assert store.reviewFingerprints() == {"leftover:1": "resolved"}


def testEventsNeverContainSecrets(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    store.addEvent("error", "open things:///update?auth-token=TOPSECRET&id=1", 0, {"header": "Bearer ya29.secret"})
    event: Dict[str, Any] = store.listEvents()[0]
    assert "TOPSECRET" not in event["message"]
    assert "ya29.secret" not in str(event["data"])


def testEventFilters(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    store.addEvent("info", "alpha", 1)
    store.addEvent("error", "beta failed", 2)
    assert [event["message"] for event in store.listEvents(level="error")] == ["beta failed"]
    assert [event["message"] for event in store.listEvents(search="alph")] == ["alpha"]
    assert [event["message"] for event in store.listEvents(run_id=2)] == ["beta failed"]
    assert store.listEvents(after_id=store.lastEventId()) == []


def testBackupRestoreAndReset(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    store.saveLink(SyncLink("t1", "g1", "l1"))
    store.markBaselined(["l1"])
    backup_name: str = store.backup().name
    store.saveLink(SyncLink("t2", "g2", "l1"))
    store.resetSyncState()
    assert store.listLinks() == [] and store.baselinedLists() == []
    store.restore(backup_name)
    assert [link.things_uuid for link in store.listLinks()] == ["t1"]
    assert store.baselinedLists() == ["l1"]
    with pytest.raises(SyncError):
        store.restore("../../etc/passwd")


def testAutomaticBackupsArePruned(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    for _ in range(5):
        store.backup(retention=2)
    assert len(store.listBackups()) == 2


def testInterruptedRunsAreClosed(tmp_path: Path) -> None:
    store: StateStore = makeStore(tmp_path)
    run_id: int = store.startRun("apply", "manual", "h")
    assert store.failInterruptedRuns() == 1
    assert store.getRun(run_id)["status"] == "failed"


# ---- settings -----------------------------------------------------------------


def testDefaultsAreSafe() -> None:
    config: SyncConfig = SyncConfig()
    assert config.schedule_enabled is False
    assert config.dry_run_default is True
    assert config.policy["in_delete"] == "queue"
    assert config.policy["in_edit_title"] == "queue"
    assert config.capture_date_as == "note"
    assert ConfigValidator().validate(config) == {}


def testDeletionsFromGoogleCanNeverBeAutomatic() -> None:
    config: SyncConfig = SyncConfig()
    config.policy["in_delete"] = "auto"
    assert "policy" in ConfigValidator().validate(config)


def testValidatorNamesTheBadField() -> None:
    config: SyncConfig = SyncConfig(date_rule="sometimes", max_removal_percent=140, quiet_start="25:00", server_port=80)
    errors: Dict[str, str] = ConfigValidator().validate(config)
    assert sorted(errors.keys()) == ["date_rule", "max_removal_percent", "quiet_end", "quiet_start", "server_port"]


def testValidatorRejectsUnknownGoogleList() -> None:
    config: SyncConfig = SyncConfig(list_bindings={"today": "gone"})
    assert "list_bindings" in ConfigValidator(["other"]).validate(config)
    assert ConfigValidator(["gone"]).validate(config) == {}


def testConfigSurvivesUnknownAndMissingKeys(tmp_path: Path) -> None:
    config: SyncConfig = configFromDict({"date_rule": "when_only", "from_the_future": 1, "policy": {"in_capture": "queue"}})
    assert config.date_rule == "when_only"
    assert config.policy["in_capture"] == "queue" and config.policy["out_create"] == "auto"
    store: ConfigStore = ConfigStore(tmp_path / "c" / "config.json")
    store.save(config)
    assert store.load().toDict() == config.toDict()
    assert stat.S_IMODE(store.config_path.stat().st_mode) == 0o600


def testOperationalSettingsDoNotChangeTheSyncHash() -> None:
    first: SyncConfig = SyncConfig()
    second: SyncConfig = SyncConfig(schedule_enabled=True, schedule_interval_minutes=30, server_port=9000)
    assert first.syncHash() == second.syncHash()
    assert first.syncHash() != SyncConfig(date_rule="none").syncHash()


# ---- list binding -------------------------------------------------------------


def testBinderReusesListsByNameAndCreatesOnlyWhenAsked(world: SyncWorld) -> None:
    world.google.removeList(world.lists["inbox"])
    config: SyncConfig = SyncConfig()
    binder: ListBinder = ListBinder(world.client())
    proposal: Dict[str, Any] = binder.bind(config, create_missing=False)
    assert proposal["missing"] == ["inbox"]
    assert config.list_bindings["today"] == world.lists["today"]
    assert world.google.writes == []
    created: Dict[str, Any] = binder.bind(config, create_missing=True)
    assert created["created"] == ["inbox"]
    titles: List[str] = sorted(item["title"] for item in world.google.task_lists)
    assert titles == ["Anytime", "Inbox", "Someday", "Today", "Upcoming"]
