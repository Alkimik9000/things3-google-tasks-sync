"""A complete miniature installation: synthetic Things, fake Google, real engine and store."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from tests.fakes.fake_google_service import FakeGoogleService
from tests.fakes.fake_things_writer import FakeThingsWriter
from tests.fakes.things_fixture import ThingsFixture
from things_sync.config.config_store import ConfigStore
from things_sync.config.sync_config import BUCKETS, BUCKET_LABELS, SyncConfig
from things_sync.engine.plan_input import PlanInput
from things_sync.engine.run_request import MODE_APPLY, MODE_DRY_RUN, RunRequest
from things_sync.engine.sync_plan import SyncPlan
from things_sync.engine.sync_planner import SyncPlanner
from things_sync.engine.sync_runner import SyncRunner
from things_sync.google.google_tasks_client import GoogleTasksClient
from things_sync.inbound.review_resolver import ReviewResolver
from things_sync.store.state_store import StateStore
from things_sync.store.sync_link import SyncLink
from things_sync.things.things_reader import ThingsReader
from things_sync.things.things_snapshot_reader import ThingsSnapshotReader


class SyncWorld:
    """Tests change Things or 'the phone', run the sync, and look at both sides."""

    def __init__(self, home: Path) -> None:
        home.mkdir(parents=True, exist_ok=True)
        self.things: ThingsFixture = ThingsFixture(home / "things.sqlite")
        self.google: FakeGoogleService = FakeGoogleService()
        self.store: StateStore = StateStore(home / "state.sqlite")
        self.config_store: ConfigStore = ConfigStore(home / "config.json")
        self.writer: FakeThingsWriter = FakeThingsWriter(self.things)
        self.notifications: List[List[str]] = []
        self.translator: Optional[Any] = None
        self.lists: Dict[str, str] = {}
        self.bindAll()

    def bindAll(self) -> None:
        """Create one Google list per Things list and bind them."""
        config: SyncConfig = self.config_store.load()
        for bucket in BUCKETS:
            self.lists[bucket] = self.google.addList(BUCKET_LABELS[bucket])["id"]
        config.list_bindings = dict(self.lists)
        self.config_store.save(config)

    def configure(self, **changes: Any) -> SyncConfig:
        config: SyncConfig = self.config_store.load()
        for name, value in changes.items():
            setattr(config, name, value)
        self.config_store.save(config)
        return config

    def setPolicy(self, **choices: str) -> None:
        config: SyncConfig = self.config_store.load()
        config.policy.update(choices)
        self.config_store.save(config)

    def client(self) -> GoogleTasksClient:
        return GoogleTasksClient(lambda: self.google, sleeper=lambda seconds: None)

    def reader(self) -> ThingsReader:
        return ThingsReader(ThingsSnapshotReader(self.things.database_path), None)

    def runner(self) -> SyncRunner:
        return SyncRunner(
            config_store=self.config_store,
            store=self.store,
            things_reader=self.reader(),
            google_client=self.client(),
            things_writer=self.writer,
            title_translator=self.translator,
            notifier=lambda title, message: self.notifications.append([title, message]),
        )

    def resolver(self) -> ReviewResolver:
        return ReviewResolver(self.config_store, self.store, self.reader(), self.client(), self.writer)

    def decide(self, choice: str, **options: Any) -> Dict[str, Any]:
        """Apply one choice to every open review item."""
        item_ids: List[int] = [item["id"] for item in self.openReviews()]
        return self.resolver().resolve(item_ids, choice, options)

    def plan(self) -> SyncPlan:
        """Plan without touching the journal."""
        config: SyncConfig = self.config_store.load()
        client: GoogleTasksClient = self.client()
        data: PlanInput = PlanInput(
            config=config,
            snapshot=self.reader().read(),
            google_tasks={list_id: client.listTasks(list_id) for list_id in config.boundListIds()},
            links=self.store.listLinks(),
            review_status=self.store.reviewFingerprints(),
            baselined_lists=self.store.baselinedLists(),
            previous_in_scope=self.store.getMeta("last_in_scope_count"),
        )
        return SyncPlanner().plan(data)

    def kinds(self) -> List[str]:
        return sorted(action.kind for action in self.plan().actions)

    def dryRun(self) -> Dict[str, Any]:
        return self.runner().run(RunRequest(mode=MODE_DRY_RUN))

    def apply(self, confirmed: Optional[List[str]] = None, trigger: str = "manual", **options: Any) -> Dict[str, Any]:
        request: RunRequest = RunRequest(mode=MODE_APPLY, trigger=trigger, confirmed_blocks=confirmed or [], **options)
        return self.runner().run(request)

    def link(self, things_uuid: str) -> SyncLink:
        link: Optional[SyncLink] = self.store.getLink(things_uuid)
        assert link is not None, "no link for " + things_uuid
        return link

    def googleTask(self, things_uuid: str) -> Dict[str, Any]:
        link: SyncLink = self.link(things_uuid)
        return self.google.find(link.google_list_id, link.google_id)

    def openReviews(self) -> List[Dict[str, Any]]:
        return self.store.listReviewItems("open")
