"""Service implementations for list_sessions and reschedule_session tools."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from app.config import normalize_id, parse_datetime_ist
from app.schemas import ListSessionsArgs, RescheduleSessionArgs, SessionView
from app.security.permissions import PermissionChecker
from app.services import ToolServiceError, parse_tool_args
from app.storage.json_store import JsonStore

RESCHEDULE_MIN_NOTICE = timedelta(hours=12)
MAX_MONTHLY_RESCHEDULES = 3


def _project_session(session: dict[str, Any]) -> dict[str, Any]:
    """Project a session record to the family-safe SessionView shape."""
    summary = session.get("summary_for_family")
    return SessionView(
        session_id=normalize_id(session["session_id"]),
        student_id=normalize_id(session["student_id"]),
        type=session["type"],
        mentor_name=session["mentor_name"],
        start=session["start"],
        duration_min=session["duration_min"],
        status=session["status"],
        summary=summary if summary else None,
    ).model_dump()


def _is_winter_break(dt: datetime) -> bool:
    """Return True if dt falls within the 30 Dec – 3 Jan winter break (FAQ F016)."""
    return (dt.month == 12 and dt.day >= 30) or (dt.month == 1 and dt.day <= 3)


def list_sessions(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """List deduplicated sessions for a student, filtered by upcoming/past and sorted earliest first."""
    args = parse_tool_args(ListSessionsArgs, raw_args)
    _, student = permissions.require_student_access(caller_id, role, args.student_id)
    target_id = normalize_id(student["student_id"])

    now = store.get_reference_now()
    sessions = store.deduplicate_sessions(store.load("sessions"))

    matched: list[tuple[datetime, dict[str, Any]]] = []
    for session in sessions:
        if normalize_id(session["student_id"]) != target_id:
            continue
        start_dt = parse_datetime_ist(session["start"])
        if args.status == "upcoming":
            if session["status"] != "scheduled" or start_dt < now:
                continue
        elif args.status == "past":
            if start_dt >= now or session["status"] == "cancelled":
                continue
        matched.append((start_dt, session))

    matched.sort(key=lambda item: item[0])
    return {"sessions": [_project_session(session) for _, session in matched]}


def reschedule_session(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Reschedule a scheduled future session and persist both session and action log updates."""
    args = parse_tool_args(RescheduleSessionArgs, raw_args)
    caller = permissions.validate_caller(caller_id, role)
    target_session_id = normalize_id(args.session_id)

    sessions = store.deduplicate_sessions(store.load("sessions"))
    session = next(
        (s for s in sessions if normalize_id(s["session_id"]) == target_session_id),
        None,
    )
    if session is None:
        raise ToolServiceError("not_found", f"Session {target_session_id} was not found.")

    _, student = permissions.require_student_access(
        caller.caller_id, caller.role, session["student_id"]
    )
    target_student_id = normalize_id(student["student_id"])

    if session["status"] in {"completed", "cancelled"}:
        raise ToolServiceError(
            "invalid_request",
            f"Cannot reschedule session {target_session_id} because it is {session['status']}.",
        )

    now = store.get_reference_now()
    old_dt = parse_datetime_ist(session["start"])
    if old_dt < now:
        raise ToolServiceError(
            "invalid_request",
            f"Cannot reschedule session {target_session_id} because its start time has already passed.",
        )

    if old_dt - now < RESCHEDULE_MIN_NOTICE:
        raise ToolServiceError(
            "invalid_request",
            "Sessions can only be rescheduled with at least 12 hours' notice.",
        )

    try:
        new_dt = parse_datetime_ist(args.new_datetime)
    except ValueError as exc:
        raise ToolServiceError(
            "invalid_request",
            f"Invalid new_datetime {args.new_datetime!r}: must be ISO-8601 with timezone.",
        ) from exc

    if new_dt <= now:
        raise ToolServiceError(
            "invalid_request",
            "New session datetime must be in the future.",
        )

    if _is_winter_break(new_dt):
        raise ToolServiceError(
            "invalid_request",
            "Sessions cannot be scheduled during the winter break (30 December to 3 January).",
        )

    # Enforce monthly reschedule limit (3 per student per month per FAQ F017)
    monthly_reschedules = 0
    for entry in store.read_action_logs():
        if (
            entry.get("tool") == "reschedule_session"
            and normalize_id(entry.get("student_id", "")) == target_student_id
        ):
            ts_raw = entry.get("timestamp")
            if ts_raw:
                ts = parse_datetime_ist(ts_raw)
                if ts.year == now.year and ts.month == now.month:
                    monthly_reschedules += 1
    if monthly_reschedules >= MAX_MONTHLY_RESCHEDULES:
        raise ToolServiceError(
            "invalid_request",
            f"Student {target_student_id} has reached the limit of {MAX_MONTHLY_RESCHEDULES} reschedules this month.",
        )

    new_start_iso = new_dt.isoformat()
    old_start_iso = session["start"]

    def _apply_reschedule(all_sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        updated_list: list[dict[str, Any]] = []
        for item in all_sessions:
            if normalize_id(item["session_id"]) == target_session_id:
                updated_item = dict(item)
                updated_item["start"] = new_start_iso
                updated_list.append(updated_item)
            else:
                updated_list.append(item)
        return updated_list

    updated_sessions = store.update("sessions", _apply_reschedule)
    updated_session = next(
        s for s in updated_sessions if normalize_id(s["session_id"]) == target_session_id
    )

    store.append_action_log(
        {
            "tool": "reschedule_session",
            "caller_id": caller.caller_id,
            "role": caller.role,
            "session_id": target_session_id,
            "student_id": target_student_id,
            "old_start": old_start_iso,
            "new_start": new_start_iso,
            "timestamp": now.isoformat(),
        }
    )

    return {"session": _project_session(updated_session)}
