"""Builds the real collaborators (Things, Google, state) from the stored settings."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from things_sync.config.config_store import ConfigStore
from things_sync.config.sync_config import SyncConfig
from things_sync.engine.sync_runner import SyncRunner
from things_sync.google.google_auth import GoogleAuth
from things_sync.google.google_tasks_client import GoogleTasksClient
from things_sync.google.keychain_store import KeychainStore
from things_sync.store.state_store import StateStore
from things_sync.things.things_app_reader import ThingsAppReader
from things_sync.things.things_reader import ThingsReader
from things_sync.things.things_snapshot_reader import ThingsSnapshotReader
from things_sync.things.things_writer import ThingsWriter
from things_sync.inbound.review_resolver import ReviewResolver
from things_sync.inbound.title_translator import TitleTranslator
from things_sync.engine.run_lock import RunLock
from things_sync.sync_error import SyncError
from things_sync.utils import appFile, notifyUser


class AppServices:
    """One place that knows how the pieces fit together in production."""

    def __init__(self, store: Optional[StateStore] = None, config_store: Optional[ConfigStore] = None) -> None:
        self.config_store: ConfigStore = config_store or ConfigStore()
        self.store: StateStore = store or StateStore()
        self.vault: KeychainStore = KeychainStore()

    def recoverInterruptedRuns(self) -> int:
        """Close run records left open by a crash, unless a run is in progress right now."""
        lock: RunLock = RunLock(appFile("run.lock"))
        try:
            lock.acquire()
        except SyncError:
            return 0
        try:
            return self.store.failInterruptedRuns()
        finally:
            lock.release()

    def isRunLockHeld(self) -> bool:
        """True while any process (this one, the CLI or the schedule) is running a sync."""
        lock: RunLock = RunLock(appFile("run.lock"))
        try:
            lock.acquire()
        except SyncError:
            return True
        lock.release()
        return False

    def config(self) -> SyncConfig:
        return self.config_store.load()

    def googleAuth(self) -> GoogleAuth:
        return GoogleAuth(self.config_store.credentialsPath(self.config()), self.vault)

    def googleClient(self) -> GoogleTasksClient:
        """A fresh client per run or request; the underlying HTTP object is not thread-safe."""
        return GoogleTasksClient(self.googleAuth().buildService)

    def snapshotReader(self) -> ThingsSnapshotReader:
        configured: str = self.config().things_db_path
        return ThingsSnapshotReader(Path(configured).expanduser() if configured else None)

    def thingsReader(self) -> ThingsReader:
        return ThingsReader(self.snapshotReader(), ThingsAppReader())

    def thingsWriter(self) -> ThingsWriter:
        return ThingsWriter(self.snapshotReader())

    def titleTranslator(self) -> TitleTranslator:
        return TitleTranslator(self.vault)

    def reviewResolver(self) -> ReviewResolver:
        return ReviewResolver(
            config_store=self.config_store,
            store=self.store,
            things_reader=self.thingsReader(),
            google_client=self.googleClient(),
            things_writer=self.thingsWriter(),
            title_translator=self.titleTranslator(),
        )

    def runner(self) -> SyncRunner:
        return SyncRunner(
            config_store=self.config_store,
            store=self.store,
            things_reader=self.thingsReader(),
            google_client=self.googleClient(),
            things_writer=self.thingsWriter(),
            title_translator=self.titleTranslator(),
            notifier=notifyUser,
        )
