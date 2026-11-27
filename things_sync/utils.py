"""Generic helpers shared by every module of the sync package."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

APP_DIR_NAME: str = "Things3GoogleSync"
HOME_ENV_VAR: str = "THINGS_SYNC_HOME"
SECRET_PATTERNS: List[str] = [
    r"(auth-token=)[^&\s\"']+",
    r"(\"(?:token|refresh_token|client_secret|access_token)\"\s*:\s*\")[^\"]+",
    r"(Bearer\s+)[A-Za-z0-9._\-]+",
    r"(sk-)[A-Za-z0-9_\-]{8,}",
]


def ensurePrivateDir(directory: Path) -> Path:
    """Create ``directory`` if needed and restrict it to the current user."""
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    return directory


def appSupportDir() -> Path:
    """Return the folder holding config, state and logs (outside the repo)."""
    override: Optional[str] = os.environ.get(HOME_ENV_VAR)
    if override:
        return ensurePrivateDir(Path(override))
    return ensurePrivateDir(Path.home() / "Library" / "Application Support" / APP_DIR_NAME)


def appFile(*parts: str) -> Path:
    """Return a path inside the application support folder."""
    target: Path = appSupportDir().joinpath(*parts)
    ensurePrivateDir(target.parent)
    return target


def repoRoot() -> Path:
    """Return the repository root (the parent of the ``things_sync`` package)."""
    return Path(__file__).resolve().parent.parent


def nowIso() -> str:
    """Return the current UTC time as an ISO 8601 string with seconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def todayIso() -> str:
    """Return the local calendar date as ``YYYY-MM-DD``."""
    return date.today().isoformat()


def formatIsoDate(year: int, month: int, day: int) -> str:
    """Build ``YYYY-MM-DD`` from numeric parts."""
    return str(year).zfill(4) + "-" + str(month).zfill(2) + "-" + str(day).zfill(2)


def isValidIsoDate(text: Optional[str]) -> bool:
    """Return True when ``text`` is a real calendar date in ``YYYY-MM-DD`` form."""
    if not text:
        return False
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def hashText(text: str) -> str:
    """Return a short stable hash of ``text``."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def hashJson(value: Any) -> str:
    """Return a short stable hash of a JSON-serialisable value."""
    return hashText(json.dumps(value, sort_keys=True, ensure_ascii=False))


def normaliseText(text: Optional[str]) -> str:
    """Normalise line endings and outer whitespace so comparisons are stable."""
    if text is None:
        return ""
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def truncateText(text: str, limit: int, marker: str) -> Tuple[str, bool]:
    """Cut ``text`` to ``limit`` characters, ending with ``marker`` when cut."""
    if len(text) <= limit:
        return text, False
    keep: int = max(0, limit - len(marker))
    return text[:keep] + marker, True


def unitLength(text: str) -> int:
    """Length in UTF-16 code units, which is how Google counts field limits."""
    return len(text) + sum(1 for character in text if ord(character) > 0xFFFF)


def truncateToUnits(text: str, limit: int, marker: str) -> Tuple[str, bool]:
    """Cut ``text`` to ``limit`` UTF-16 units, ending with ``marker`` when cut."""
    if unitLength(text) <= limit:
        return text, False
    budget: int = max(0, limit - unitLength(marker))
    used: int = 0
    kept: int = 0
    for character in text:
        width: int = 2 if ord(character) > 0xFFFF else 1
        if used + width > budget:
            break
        used += width
        kept += 1
    return text[:kept].rstrip() + marker, True


def readJsonFile(path: Path, default: Any) -> Any:
    """Read a JSON file, returning ``default`` when it is missing or invalid."""
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return default


def writeTextPrivate(path: Path, text: str) -> None:
    """Write ``text`` atomically to ``path`` with owner-only permissions."""
    ensurePrivateDir(path.parent)
    handle, temp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".")
    with os.fdopen(handle, "w", encoding="utf-8") as temp_file:
        temp_file.write(text)
    os.chmod(temp_name, 0o600)
    os.replace(temp_name, path)


def writeJsonAtomic(path: Path, value: Any) -> None:
    """Write a JSON value atomically with owner-only permissions."""
    writeTextPrivate(path, json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True))


def runProcess(arguments: Sequence[str], input_text: Optional[str] = None, timeout_seconds: int = 60) -> Tuple[int, str, str]:
    """Run a command and return ``(exit_code, stdout, stderr)``; never raises on failure."""
    try:
        result: "subprocess.CompletedProcess[str]" = subprocess.run(
            list(arguments), input=input_text, capture_output=True, text=True, timeout=timeout_seconds
        )
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after " + str(timeout_seconds) + " seconds"
    except OSError as error:
        return 127, "", str(error)
    return result.returncode, result.stdout, result.stderr


def redactSecrets(text: str) -> str:
    """Mask tokens and keys so they never reach logs or exported bundles."""
    redacted: str = text
    for pattern in SECRET_PATTERNS:
        redacted = re.sub(pattern, r"\1<redacted>", redacted)
    return redacted


def escapeAppleScript(text: str) -> str:
    """Escape ``text`` for use inside an AppleScript string literal."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def notifyUser(title: str, message: str) -> bool:
    """Show a macOS notification; returns False when it could not be shown."""
    script: str = (
        'display notification "' + escapeAppleScript(message) + '" with title "' + escapeAppleScript(title) + '"'
    )
    exit_code, _, _ = runProcess(["osascript", "-e", script], timeout_seconds=10)
    return exit_code == 0


def openInFinder(folder: Path) -> bool:
    """Show a folder in Finder; returns False when macOS could not open it."""
    exit_code, _, _ = runProcess(["open", str(folder)], timeout_seconds=10)
    return exit_code == 0


def countBy(items: Sequence[Any], key_name: str) -> Dict[str, int]:
    """Count objects or dicts by one attribute or key."""
    counts: Dict[str, int] = {}
    for item in items:
        value: Any = item.get(key_name) if isinstance(item, dict) else getattr(item, key_name)
        label: str = str(value)
        counts[label] = counts.get(label, 0) + 1
    return counts


def minutesOfDay(clock_text: str) -> Optional[int]:
    """Convert ``HH:MM`` to minutes after midnight, or None when malformed."""
    match: "Optional[re.Match[str]]" = re.fullmatch(r"(\d{1,2}):(\d{2})", clock_text.strip())
    if not match:
        return None
    hours: int = int(match.group(1))
    minutes: int = int(match.group(2))
    if hours > 23 or minutes > 59:
        return None
    return hours * 60 + minutes


def isWithinQuietHours(quiet_start: str, quiet_end: str, current: Optional[datetime] = None) -> bool:
    """Return True when the local time falls inside the configured quiet window."""
    start_minutes: Optional[int] = minutesOfDay(quiet_start) if quiet_start else None
    end_minutes: Optional[int] = minutesOfDay(quiet_end) if quiet_end else None
    if start_minutes is None or end_minutes is None or start_minutes == end_minutes:
        return False
    moment: datetime = current or datetime.now()
    now_minutes: int = moment.hour * 60 + moment.minute
    if start_minutes < end_minutes:
        return start_minutes <= now_minutes < end_minutes
    return now_minutes >= start_minutes or now_minutes < end_minutes
