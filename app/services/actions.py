"""Service implementations for escalate_to_coach and log_feedback tools."""

from __future__ import annotations

from typing import Any

from app.config import normalize_id
from app.schemas import (
    EscalateToCoachArgs,
    FeedbackView,
    LogFeedbackArgs,
    TaskView,
)
from app.security.permissions import PermissionChecker
from app.services import ToolServiceError, parse_tool_args
from app.storage.json_store import JsonStore


def _next_sequence_id(store: JsonStore, tool_name: str, id_field: str, prefix: str) -> str:
    """Generate a deterministic unique ID (e.g. T-0001, FB-0001) from actions_log.jsonl."""
    existing = [
        entry
        for entry in store.read_action_logs()
        if entry.get("tool") == tool_name and id_field in entry
    ]
    seq = len(existing) + 1
    existing_ids = {entry[id_field] for entry in existing}
    candidate = f"{prefix}{seq:04d}"
    while candidate in existing_ids:
        seq += 1
        candidate = f"{prefix}{seq:04d}"
    return candidate


def escalate_to_coach(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Create and log a coach escalation task for an authorized student."""
    args = parse_tool_args(EscalateToCoachArgs, raw_args)
    caller, student = permissions.require_student_access(caller_id, role, args.student_id)

    reason = args.reason.strip()
    summary = args.summary.strip()
    if not reason:
        raise ToolServiceError("invalid_request", "'reason' must not be empty.")
    if not summary:
        raise ToolServiceError("invalid_request", "'summary' must not be empty.")

    target_student_id = normalize_id(student["student_id"])
    coach_id = normalize_id(student["coach_id"])
    task_id = _next_sequence_id(store, "escalate_to_coach", "task_id", "T-")
    now = store.get_reference_now()

    store.append_action_log(
        {
            "tool": "escalate_to_coach",
            "task_id": task_id,
            "student_id": target_student_id,
            "coach_id": coach_id,
            "reason": reason,
            "summary": summary,
            "caller_id": caller.caller_id,
            "role": caller.role,
            "timestamp": now.isoformat(),
        }
    )

    task = TaskView(
        task_id=task_id,
        student_id=target_student_id,
        coach_id=coach_id,
        reason=reason,
    ).model_dump()
    return {"task": task}


def log_feedback(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Record student/parent/coach feedback in actions_log.jsonl without altering student records."""
    args = parse_tool_args(LogFeedbackArgs, raw_args)
    caller, student = permissions.require_student_access(caller_id, role, args.student_id)

    text = args.text.strip()
    if not text:
        raise ToolServiceError("invalid_request", "'text' must not be empty.")

    target_student_id = normalize_id(student["student_id"])
    feedback_id = _next_sequence_id(store, "log_feedback", "feedback_id", "FB-")
    now = store.get_reference_now()

    store.append_action_log(
        {
            "tool": "log_feedback",
            "feedback_id": feedback_id,
            "student_id": target_student_id,
            "text": text,
            "caller_id": caller.caller_id,
            "role": caller.role,
            "timestamp": now.isoformat(),
        }
    )

    feedback = FeedbackView(
        feedback_id=feedback_id,
        student_id=target_student_id,
    ).model_dump()
    return {"feedback": feedback}
