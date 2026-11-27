"""Decoding of the packed date and time integers in the Things database.

``startDate`` and ``deadline`` hold ``year << 16 | month << 12 | day << 7``.
``reminderTime`` holds ``hour << 26 | minute << 20``. Repeating templates carry
a year-4001 sentinel instead of a real date.
"""

from __future__ import annotations

from typing import Optional

from things_sync.utils import formatIsoDate, isValidIsoDate

SENTINEL_YEAR: int = 4000


def decodeThingsDate(value: Optional[int]) -> Optional[str]:
    """Return ``YYYY-MM-DD`` for a packed date, or None when unset or invalid."""
    if not value:
        return None
    iso_date: str = formatIsoDate(value >> 16, (value >> 12) & 0xF, (value >> 7) & 0x1F)
    return iso_date if isValidIsoDate(iso_date) else None


def encodeThingsDate(iso_date: str) -> int:
    """Pack ``YYYY-MM-DD`` the way Things stores it (used by test fixtures)."""
    year_text, month_text, day_text = iso_date.split("-")
    return (int(year_text) << 16) | (int(month_text) << 12) | (int(day_text) << 7)


def decodeThingsTime(value: Optional[int]) -> Optional[str]:
    """Return ``HH:MM`` for a packed reminder time, or None when unset."""
    if value is None:
        return None
    hours: int = (value >> 26) & 0x1F
    minutes: int = (value >> 20) & 0x3F
    if hours > 23 or minutes > 59:
        return None
    return str(hours).zfill(2) + ":" + str(minutes).zfill(2)


def isSentinelDate(iso_date: Optional[str]) -> bool:
    """Return True for the far-future placeholder of repeating templates."""
    return bool(iso_date) and int(str(iso_date)[:4]) >= SENTINEL_YEAR
