"""Configuration, dataset paths, and date/time utilities for the Alcovia backend."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

BASE_DIR: Final[Path] = Path(__file__).resolve().parent.parent
SEED_DATA_DIR: Final[Path] = BASE_DIR / "data"


def get_storage_paths() -> tuple[Path, Path, Path]:
    """Resolve (data_dir, backup_dir, actions_log_path) for local or persistent-disk deployment."""
    storage_env = os.getenv("ALCOVIA_STORAGE_DIR", "").strip()
    if storage_env:
        root = Path(storage_env)
        return root / "data", root / ".data_backup", root / "actions_log.jsonl"
    return SEED_DATA_DIR, BASE_DIR / ".data_backup", BASE_DIR / "actions_log.jsonl"


DATA_DIR, BACKUP_DIR, ACTIONS_LOG_PATH = get_storage_paths()

try:
    IST: Final[timezone | ZoneInfo] = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    IST = timezone(timedelta(hours=5, minutes=30))

DATA_FILES: Final[dict[str, Path]] = {
    "students": DATA_DIR / "students.json",
    "parents": DATA_DIR / "parents.json",
    "coaches": DATA_DIR / "coaches.json",
    "roadmaps": DATA_DIR / "roadmaps.json",
    "sessions": DATA_DIR / "sessions.json",
    "progress_logs": DATA_DIR / "progress_logs.json",
    "faqs": DATA_DIR / "faqs.json",
    "meta": DATA_DIR / "meta.json",
    "sample_calls": DATA_DIR / "sample_calls.json",
}


def normalize_id(identifier: str) -> str:
    """Normalize entity identifiers (e.g. 'st003' or ' ST003 ') to uppercase trimmed form."""
    return identifier.strip().upper()


def normalize_name(name: str) -> str:
    """Collapse surrounding whitespace for name comparisons without altering case."""
    return " ".join(name.strip().split())


def parse_datetime_ist(value: str) -> datetime:
    """Parse an ISO-8601 datetime string (including UTC 'Z' or offset) into IST.

    Raises:
        ValueError: If the string is invalid or lacks timezone information.
    """
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        raise ValueError(f"Datetime must include a timezone offset: {value!r}")
    return dt.astimezone(IST)


def parse_flexible_date(value: str) -> date:
    """Parse 'YYYY-MM-DD' or 'DD/MM/YYYY' date strings into a date object.

    Progress logs contain mixed formats (e.g. '2026-11-06' and '17/12/2026').
    """
    raw = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date format (expected YYYY-MM-DD or DD/MM/YYYY): {value!r}")


def format_iso_date(value: str) -> str:
    """Normalize a supported date string to 'YYYY-MM-DD'."""
    return parse_flexible_date(value).isoformat()


def get_reference_now(meta: dict[str, str]) -> datetime:
    """Return the reference current datetime from meta.json in its configured timezone."""
    now_raw = meta.get("now")
    if not now_raw:
        raise ValueError("meta.json is missing the 'now' field.")
    tz_name = meta.get("timezone", "Asia/Kolkata")
    try:
        tz: timezone | ZoneInfo = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = IST
    return parse_datetime_ist(now_raw).astimezone(tz)
