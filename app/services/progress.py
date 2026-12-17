"""Service implementation for the get_progress tool."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.config import normalize_id, parse_flexible_date
from app.schemas import GetProgressArgs, ProgressEntryView
from app.security.permissions import PermissionChecker
from app.services import ToolServiceError, parse_tool_args
from app.storage.json_store import JsonStore


def get_progress(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Retrieve a student's progress logs within an optional inclusive date range."""
    args = parse_tool_args(GetProgressArgs, raw_args)
    _, student = permissions.require_student_access(caller_id, role, args.student_id)
    target_id = normalize_id(student["student_id"])

    from_dt: date | None = None
    to_dt: date | None = None
    if args.from_date is not None:
        try:
            from_dt = parse_flexible_date(args.from_date)
        except ValueError as exc:
            raise ToolServiceError("invalid_request", f"Invalid 'from' date: {exc}") from exc

    if args.to_date is not None:
        try:
            to_dt = parse_flexible_date(args.to_date)
        except ValueError as exc:
            raise ToolServiceError("invalid_request", f"Invalid 'to' date: {exc}") from exc

    if from_dt is not None and to_dt is not None and from_dt > to_dt:
        raise ToolServiceError(
            "invalid_request",
            "'from' date must not be later than 'to' date.",
        )

    logs = store.load("progress_logs")
    matched: list[tuple[date, dict[str, Any]]] = []
    for entry in logs:
        if normalize_id(entry["student_id"]) != target_id:
            continue
        entry_date = parse_flexible_date(entry["date"])
        if from_dt is not None and entry_date < from_dt:
            continue
        if to_dt is not None and entry_date > to_dt:
            continue
        matched.append((entry_date, entry))

    matched.sort(key=lambda item: (item[0], item[1]["log_id"]))

    entries = [
        ProgressEntryView(
            log_id=entry["log_id"],
            student_id=target_id,
            date=entry_date.isoformat(),
            text=entry["text"],
        ).model_dump()
        for entry_date, entry in matched
    ]
    return {"entries": entries}
