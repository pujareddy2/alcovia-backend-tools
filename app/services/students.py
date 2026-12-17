"""Service implementation for the list_students tool."""

from __future__ import annotations

from typing import Any

from app.config import normalize_name
from app.schemas import ListStudentsArgs, StudentSummary
from app.security.permissions import PermissionChecker
from app.services import parse_tool_args
from app.storage.json_store import JsonStore


def list_students(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """List students the caller is authorized to act for, optionally filtered by name."""
    args = parse_tool_args(ListStudentsArgs, raw_args)
    accessible = permissions.get_accessible_students(caller_id, role)

    if args.name is not None:
        query = normalize_name(args.name).lower()
        if query:
            accessible = [
                student
                for student in accessible
                if query in normalize_name(student["name"]).lower()
            ]

    summaries = [
        StudentSummary(
            student_id=student["student_id"],
            name=student["name"],
            grade=student["grade"],
            coach_id=student["coach_id"],
            status=student["status"],
        ).model_dump()
        for student in accessible
    ]
    return {"students": summaries}
