"""Shared pytest fixtures. Every test gets its own private application folder."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator

import pytest

from tests.fakes.sync_world import SyncWorld
from things_sync.utils import HOME_ENV_VAR


@pytest.fixture(autouse=True)
def isolatedHome(tmp_path: Path, monkeypatch: Any) -> Iterator[Path]:
    """Point the app-support folder at a temp dir so tests never touch real state."""
    home: Path = tmp_path / "app-home"
    monkeypatch.setenv(HOME_ENV_VAR, str(home))
    yield home


@pytest.fixture
def world(tmp_path: Path) -> Iterator[SyncWorld]:
    sync_world: SyncWorld = SyncWorld(tmp_path / "world")
    yield sync_world
    sync_world.store.close()
