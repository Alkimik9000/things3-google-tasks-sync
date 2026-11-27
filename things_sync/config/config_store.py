"""Loading and saving the settings file."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

from things_sync.config.sync_config import SyncConfig, configFromDict
from things_sync.utils import appFile, readJsonFile, writeJsonAtomic


class ConfigStore:
    """Persist settings as JSON in the application support folder."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.config_path: Path = config_path or appFile("config.json")

    def load(self) -> SyncConfig:
        """Return stored settings, or defaults when nothing is stored yet."""
        raw: Dict[str, Any] = readJsonFile(self.config_path, {})
        return configFromDict(raw if isinstance(raw, dict) else {})

    def save(self, config: SyncConfig) -> None:
        """Write settings atomically."""
        writeJsonAtomic(self.config_path, config.toDict())

    def credentialsPath(self, config: SyncConfig) -> Path:
        """Return the OAuth client file location (configured or default)."""
        if config.credentials_path:
            return Path(config.credentials_path).expanduser()
        return appFile("credentials.json")
