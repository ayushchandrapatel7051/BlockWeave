"""UTC timestamp helpers to prevent host local-timezone drift and naive/aware mismatches."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional


def utc_now() -> datetime:
    """Return the current instant as a timezone-aware UTC ``datetime``."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalize a ``datetime`` to timezone-aware UTC.

    Legacy naive ``datetime`` values (e.g. from pre-migration DB rows or
    in-memory test fixtures) are treated as UTC rather than host local time.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_from_timestamp(unix_seconds: float | int) -> datetime:
    """Convert Unix epoch seconds into a timezone-aware UTC ``datetime``."""
    return datetime.fromtimestamp(float(unix_seconds), tz=timezone.utc)


def utc_iso_now() -> str:
    """Return the current UTC instant as an ISO-8601 string with ``Z`` suffix."""
    return utc_now().isoformat().replace("+00:00", "Z")


def format_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """Serialize a ``datetime`` as an explicit UTC ISO-8601 string (``...Z``)."""
    dt_utc = ensure_utc(dt)
    if dt_utc is None:
        return None
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def format_utc_display(dt: Optional[datetime]) -> Optional[str]:
    """Format a ``datetime`` for human/report display with explicit ``UTC`` suffix."""
    dt_utc = ensure_utc(dt)
    if dt_utc is None:
        return None
    return dt_utc.strftime("%Y-%m-%d %H:%M:%S UTC")
