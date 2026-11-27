"""Makes sure only one sync runs at a time, across processes."""

from __future__ import annotations

import fcntl
import os
from pathlib import Path
from typing import Any, Optional

from things_sync.sync_error import SyncError


class RunLock:
    """An advisory file lock; the operating system releases it if the process dies."""

    def __init__(self, lock_path: Path) -> None:
        self.lock_path: Path = lock_path
        self.handle: Optional[int] = None

    def acquire(self) -> None:
        handle: int = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(handle)
            raise SyncError("locked", "Another sync is already running. Wait for it to finish, or cancel it.")
        self.handle = handle

    def release(self) -> None:
        if self.handle is not None:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            os.close(self.handle)
            self.handle = None

    def __enter__(self) -> "RunLock":
        self.acquire()
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.release()
