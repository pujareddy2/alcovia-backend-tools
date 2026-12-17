"""Tests for centralized RBAC permissions backed by the real dataset."""

from __future__ import annotations

import pytest

from app.security.permissions import (
    EntityNotFoundError,
    ForbiddenAccessError,
    InvalidRoleError,
    PermissionChecker,
)
from app.storage.json_store import JsonStore


@pytest.fixture()
def checker() -> PermissionChecker:
    return PermissionChecker(JsonStore())


def test_teen_can_only_access_own_record(checker: PermissionChecker) -> None:
    ctx, student = checker.require_student_access("ST001", "teen", "ST001")
    assert ctx.caller_id == "ST001"
    assert student["name"] == "Ishaan Verma"

    # Case-insensitive normalization works for ST003 / st003
    ctx_norm, _ = checker.require_student_access("st003", "teen", "ST003")
    assert ctx_norm.caller_id == "ST003"

    with pytest.raises(ForbiddenAccessError):
        checker.require_student_access("ST001", "teen", "ST002")


def test_parent_p004_can_access_both_children_only(checker: PermissionChecker) -> None:
    students = checker.get_accessible_students("P004", "parent")
    ids = {s["student_id"] for s in students}
    assert ids == {"ST005", "ST006"}

    assert checker.can_access_student("P004", "parent", "ST005") is True
    assert checker.can_access_student("P004", "parent", "ST006") is True
    assert checker.can_access_student("P004", "parent", "ST001") is False


def test_student_st008_accessible_by_both_parents(checker: PermissionChecker) -> None:
    assert checker.can_access_student("P006", "parent", "ST008") is True
    assert checker.can_access_student("P007", "parent", "ST008") is True
    assert checker.can_access_student("P006", "parent", "ST007") is False


def test_coach_assignments_verified_against_dataset(checker: PermissionChecker) -> None:
    c01_ids = {s["student_id"] for s in checker.get_accessible_students("C01", "coach")}
    assert c01_ids == {"ST001", "ST002", "ST005", "ST008", "ST012"}

    # P004's children have different coaches (ST005 -> C01, ST006 -> C02)
    assert checker.can_access_student("C01", "coach", "ST005") is True
    assert checker.can_access_student("C01", "coach", "ST006") is False
    assert checker.can_access_student("C02", "coach", "ST006") is True


def test_role_spoofing_and_unknown_identities_rejected(checker: PermissionChecker) -> None:
    with pytest.raises(ForbiddenAccessError):
        checker.validate_caller("P001", "coach")

    with pytest.raises(ForbiddenAccessError):
        checker.validate_caller("ST001", "parent")

    with pytest.raises(ForbiddenAccessError):
        checker.validate_caller("C01", "teen")

    with pytest.raises(ForbiddenAccessError):
        checker.validate_caller("P999", "parent")

    with pytest.raises(InvalidRoleError):
        checker.validate_caller("P001", "admin")

    with pytest.raises(EntityNotFoundError):
        checker.require_student_access("C01", "coach", "ST999")


def test_faq_audience_and_internal_note_redaction(checker: PermissionChecker) -> None:
    store = JsonStore()
    faqs = store.load("faqs")
    internal_faqs = [f for f in faqs if f["audience"] == "internal"]
    assert len(internal_faqs) == 2

    for faq in internal_faqs:
        assert checker.can_access_faq("teen", faq) is False
        assert checker.can_access_faq("parent", faq) is False
        assert checker.can_access_faq("coach", faq) is True

    sessions = store.load("sessions")
    s010 = next(s for s in sessions if s["session_id"] == "S010")
    parent_view = checker.sanitize_session_for_caller(s010, "parent")
    assert "internal_note" not in parent_view
    assert parent_view["summary"] == s010["summary_for_family"]

    coach_view = checker.sanitize_session_for_caller(s010, "coach")
    assert coach_view["internal_note"] == s010["internal_note"]
