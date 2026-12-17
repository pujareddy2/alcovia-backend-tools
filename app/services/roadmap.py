"""Service implementation for the get_roadmap tool."""

from __future__ import annotations

from typing import Any

from app.config import normalize_id
from app.schemas import GetRoadmapArgs
from app.security.permissions import PermissionChecker
from app.services import ToolServiceError, parse_tool_args
from app.storage.json_store import JsonStore


def get_roadmap(
    store: JsonStore,
    permissions: PermissionChecker,
    caller_id: str,
    role: str,
    raw_args: dict[str, Any],
) -> dict[str, Any]:
    """Retrieve a student's roadmap, goals, and milestones without fabricating missing data."""
    args = parse_tool_args(GetRoadmapArgs, raw_args)
    _, student = permissions.require_student_access(caller_id, role, args.student_id)
    target_id = normalize_id(student["student_id"])

    roadmaps = store.load("roadmaps")
    for roadmap in roadmaps:
        if normalize_id(roadmap["student_id"]) == target_id:
            return roadmap

    raise ToolServiceError("not_found", f"No roadmap found for student {target_id}.")
