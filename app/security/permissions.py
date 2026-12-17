"""Centralized role-based access control backed by the live JSON dataset."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import normalize_id
from app.schemas import Role
from app.storage.json_store import JsonStore

VALID_ROLES: frozenset[str] = frozenset({"teen", "parent", "coach"})


class AccessControlError(Exception):
    """Base exception for authentication, authorization, and lookup errors."""

    code: str = "forbidden"


class InvalidRoleError(AccessControlError):
    """Raised when an unsupported role is supplied."""

    code = "invalid_request"


class ForbiddenAccessError(AccessControlError):
    """Raised when a caller cannot be verified or lacks access to a resource."""

    code = "forbidden"


class EntityNotFoundError(AccessControlError):
    """Raised when a requested student or resource does not exist."""

    code = "not_found"


@dataclass(frozen=True)
class CallerContext:
    """Verified identity and resolved student scope for an authenticated request."""

    caller_id: str
    role: Role
    name: str
    allowed_student_ids: frozenset[str]


class PermissionChecker:
    """Validates caller identities, roles, and student/resource access rules."""

    def __init__(self, store: JsonStore) -> None:
        self.store = store

    def validate_caller(self, caller_id: str, role: str) -> CallerContext:
        """Verify that caller_id exists and genuinely holds the claimed role."""
        if role not in VALID_ROLES:
            raise InvalidRoleError(f"Unsupported role: {role!r}")

        norm_caller_id = normalize_id(caller_id)
        if not norm_caller_id:
            raise ForbiddenAccessError("Caller ID must not be empty.")

        students = self._load_students_by_id()

        if role == "teen":
            student = students.get(norm_caller_id)
            if student is None:
                raise ForbiddenAccessError(
                    f"Caller {caller_id!r} is not a registered student."
                )
            return CallerContext(
                caller_id=norm_caller_id,
                role="teen",
                name=student["name"],
                allowed_student_ids=frozenset({norm_caller_id}),
            )

        if role == "parent":
            parents = self._load_parents_by_id()
            parent = parents.get(norm_caller_id)
            if parent is None:
                raise ForbiddenAccessError(
                    f"Caller {caller_id!r} is not a registered parent."
                )
            declared_students = {normalize_id(sid) for sid in parent.get("student_ids", [])}
            linked_students = {
                sid
                for sid, sdata in students.items()
                if norm_caller_id in {normalize_id(pid) for pid in sdata.get("parent_ids", [])}
            }
            # Require bidirectional agreement between parents.json and students.json
            allowed = frozenset(declared_students & linked_students)
            return CallerContext(
                caller_id=norm_caller_id,
                role="parent",
                name=parent["name"],
                allowed_student_ids=allowed,
            )

        # role == "coach"
        coaches = self._load_coaches_by_id()
        coach = coaches.get(norm_caller_id)
        if coach is None:
            raise ForbiddenAccessError(
                f"Caller {caller_id!r} is not a registered coach."
            )
        declared_students = {normalize_id(sid) for sid in coach.get("student_ids", [])}
        assigned_students = {
            sid
            for sid, sdata in students.items()
            if normalize_id(sdata.get("coach_id", "")) == norm_caller_id
        }
        # Require bidirectional agreement between coaches.json and students.json
        allowed = frozenset(declared_students & assigned_students)
        return CallerContext(
            caller_id=norm_caller_id,
            role="coach",
            name=coach["name"],
            allowed_student_ids=allowed,
        )

    def require_student_access(
        self,
        caller_id: str,
        role: str,
        student_id: str,
    ) -> tuple[CallerContext, dict[str, Any]]:
        """Verify caller identity and authorize access to the target student."""
        caller = self.validate_caller(caller_id, role)
        norm_student_id = normalize_id(student_id)
        students = self._load_students_by_id()

        student = students.get(norm_student_id)
        if student is None:
            raise EntityNotFoundError(f"Student {student_id!r} was not found.")

        if norm_student_id not in caller.allowed_student_ids:
            raise ForbiddenAccessError(
                f"Caller {caller.caller_id} ({caller.role}) is not authorized to access student {norm_student_id}."
            )

        return caller, student

    def can_access_student(self, caller_id: str, role: str, student_id: str) -> bool:
        """Return True if caller is authenticated and authorized for student_id."""
        try:
            self.require_student_access(caller_id, role, student_id)
            return True
        except AccessControlError:
            return False

    def get_accessible_students(self, caller_id: str, role: str) -> list[dict[str, Any]]:
        """Return student records the validated caller is permitted to view."""
        caller = self.validate_caller(caller_id, role)
        students = self.store.load("students")
        return [
            s
            for s in students
            if normalize_id(s["student_id"]) in caller.allowed_student_ids
        ]

    @staticmethod
    def can_access_faq(role: str, faq: dict[str, Any]) -> bool:
        """Enforce FAQ audience visibility ('internal' is restricted to coaches)."""
        audience = faq.get("audience", "all")
        if audience == "internal":
            return role == "coach"
        return audience == "all"

    @staticmethod
    def can_view_internal_notes(role: str) -> bool:
        """Internal session notes are strictly restricted to coaches."""
        return role == "coach"

    @staticmethod
    def sanitize_session_for_caller(session: dict[str, Any], role: str) -> dict[str, Any]:
        """Project a session record safely for the caller role, stripping internal_note."""
        projected = {
            "session_id": session["session_id"],
            "student_id": normalize_id(session["student_id"]),
            "type": session["type"],
            "mentor_name": session["mentor_name"],
            "start": session["start"],
            "duration_min": session["duration_min"],
            "status": session["status"],
            "summary": session.get("summary_for_family") or None,
        }
        if role == "coach":
            projected["internal_note"] = session.get("internal_note")
        return projected

    def _load_students_by_id(self) -> dict[str, dict[str, Any]]:
        return {
            normalize_id(item["student_id"]): item
            for item in self.store.load("students")
        }

    def _load_parents_by_id(self) -> dict[str, dict[str, Any]]:
        return {
            normalize_id(item["parent_id"]): item
            for item in self.store.load("parents")
        }

    def _load_coaches_by_id(self) -> dict[str, dict[str, Any]]:
        return {
            normalize_id(item["coach_id"]): item
            for item in self.store.load("coaches")
        }
