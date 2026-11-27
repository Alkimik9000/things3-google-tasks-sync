"""The services object of the control center, built on a ``SyncWorld``."""

from __future__ import annotations

from typing import Any

from tests.fakes.fake_google_auth import FakeGoogleAuth
from tests.fakes.memory_vault import MemoryVault
from tests.fakes.sync_world import SyncWorld
from things_sync.config.sync_config import SyncConfig
from things_sync.engine.run_lock import RunLock
from things_sync.inbound.review_resolver import ReviewResolver
from things_sync.inbound.title_translator import TitleTranslator
from things_sync.sync_error import SyncError
from things_sync.things.things_snapshot_reader import ThingsSnapshotReader
from things_sync.utils import appFile


class FakeServices:
    """Same surface as ``AppServices``; everything external is fake."""

    def __init__(self, world: SyncWorld) -> None:
        self.world: SyncWorld = world
        self.store: Any = world.store
        self.config_store: Any = world.config_store
        self.auth: FakeGoogleAuth = FakeGoogleAuth()
        self.vault: MemoryVault = MemoryVault()

    def config(self) -> SyncConfig:
        return self.config_store.load()

    def googleAuth(self) -> FakeGoogleAuth:
        return self.auth

    def googleClient(self) -> Any:
        return self.world.client()

    def snapshotReader(self) -> ThingsSnapshotReader:
        return ThingsSnapshotReader(self.world.things.database_path)

    def thingsReader(self) -> Any:
        return self.world.reader()

    def thingsWriter(self) -> Any:
        return self.world.writer

    def titleTranslator(self) -> TitleTranslator:
        return TitleTranslator(self.vault, poster=lambda url, headers, body: {})

    def runner(self) -> Any:
        return self.world.runner()

    def reviewResolver(self) -> ReviewResolver:
        return ReviewResolver(
            self.config_store, self.store, self.world.reader(), self.world.client(), self.world.writer
        )

    def isRunLockHeld(self) -> bool:
        lock: RunLock = RunLock(appFile("run.lock"))
        try:
            lock.acquire()
        except SyncError:
            return True
        lock.release()
        return False

    def recoverInterruptedRuns(self) -> int:
        return self.store.failInterruptedRuns()
