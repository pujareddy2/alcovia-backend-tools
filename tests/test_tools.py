"""Comprehensive Phase 2 tests covering all 8 tools, /tools, /reset, permissions, and edge cases."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import DATA_DIR
from app.main import create_app
from app.storage.json_store import JsonStore


@pytest.fixture()
def isolated_env(tmp_path: Path):
    """Provide an isolated FastAPI TestClient and JsonStore backed by a temp copy of data/."""
    data_copy = tmp_path / "data"
    shutil.copytree(DATA_DIR, data_copy)
    backup_dir = tmp_path / ".data_backup"
    log_path = tmp_path / "actions_log.jsonl"
    store = JsonStore(data_dir=data_copy, backup_dir=backup_dir, actions_log_path=log_path)
    app = create_app(store=store)
    return TestClient(app), store


def _call(client: TestClient, tool: str, caller_id: str, role: str, args: dict | None = None):
    return client.post(
        f"/tools/{tool}",
        json={
            "caller_id": caller_id,
            "role": role,
            "args": {} if args is None else args,
        },
    )


# ---------------------------------------------------------------------------
# Sample calls compatibility
# ---------------------------------------------------------------------------


def test_all_eight_sample_calls_match_expected_responses(isolated_env) -> None:
    client, _ = isolated_env
    samples = json.loads((DATA_DIR / "sample_calls.json").read_text(encoding="utf-8"))

    for sample in samples:
        tool = sample["tool"]
        req = sample["request"]
        expected = sample["response"]

        resp = client.post(f"/tools/{tool}", json=req)
        assert resp.status_code == 200, f"{tool} failed HTTP status: {resp.text}"
        body = resp.json()

        if tool == "search_faqs":
            # Per sample_calls.json note: right entry must come first
            assert body["ok"] is True
            assert body["data"]["results"][0] == expected["data"]["results"][0]
        else:
            assert body == expected, f"Mismatch for {tool}: {body} != {expected}"


# ---------------------------------------------------------------------------
# Tool discovery (/tools) and unknown tools
# ---------------------------------------------------------------------------


def test_get_tools_returns_all_eight_definitions(isolated_env) -> None:
    client, _ = isolated_env
    resp = client.get("/tools")
    assert resp.status_code == 200
    tools = resp.json()
    assert isinstance(tools, list)
    assert len(tools) == 8

    names = [t["name"] for t in tools]
    assert names == [
        "list_students",
        "get_roadmap",
        "list_sessions",
        "get_progress",
        "search_faqs",
        "reschedule_session",
        "escalate_to_coach",
        "log_feedback",
    ]
    for t in tools:
        assert len(t["description"]) > 40
        assert "parameters" in t
        assert t["parameters"]["type"] == "object"
        assert "required" in t and "optional" in t


def test_unknown_tool_and_malformed_request_errors(isolated_env) -> None:
    client, _ = isolated_env

    resp = client.post("/tools/nonexistent_tool", json={"caller_id": "P001", "role": "parent", "args": {}})
    assert resp.status_code == 404
    assert resp.json()["ok"] is False
    assert resp.json()["error"]["code"] == "not_found"

    # Malformed request missing caller_id returns invalid_request envelope (no stack trace)
    bad = client.post("/tools/list_students", json={"role": "parent", "args": {}})
    assert bad.status_code == 400
    assert bad.json()["ok"] is False
    assert bad.json()["error"]["code"] == "invalid_request"


# ---------------------------------------------------------------------------
# TOOL 1: list_students
# ---------------------------------------------------------------------------


def test_list_students_permissions_and_filtering(isolated_env) -> None:
    client, _ = isolated_env

    # P004 sees both children ST005 & ST006, without phone/parent_ids/joined_on
    r = _call(client, "list_students", "P004", "parent")
    body = r.json()
    assert body["ok"] is True
    students = body["data"]["students"]
    assert {s["student_id"] for s in students} == {"ST005", "ST006"}
    for s in students:
        assert set(s.keys()) == {"student_id", "name", "grade", "coach_id", "status"}

    # P007 sees ST008
    r_p7 = _call(client, "list_students", "P007", "parent").json()
    assert [s["student_id"] for s in r_p7["data"]["students"]] == ["ST008"]

    # Coach C02 has both Aarav Mehta (ST003) and " aarav khanna" (ST011)
    r_c02 = _call(client, "list_students", "C02", "coach", {"name": "  AARAV  "}).json()
    assert r_c02["ok"] is True
    assert {s["student_id"] for s in r_c02["data"]["students"]} == {"ST003", "ST011"}

    # Teen sees only self; non-matching name filter returns empty list
    r_teen = _call(client, "list_students", "ST001", "teen").json()
    assert [s["student_id"] for s in r_teen["data"]["students"]] == ["ST001"]

    r_none = _call(client, "list_students", "ST001", "teen", {"name": "Diya"}).json()
    assert r_none["ok"] is True
    assert r_none["data"]["students"] == []


def test_list_students_auth_and_arg_validation(isolated_env) -> None:
    client, _ = isolated_env

    # Role spoofing
    spoof = _call(client, "list_students", "P001", "coach").json()
    assert spoof["ok"] is False
    assert spoof["error"]["code"] == "forbidden"

    # Invalid role
    bad_role = _call(client, "list_students", "P001", "admin").json()
    assert bad_role["ok"] is False
    assert bad_role["error"]["code"] == "invalid_request"

    # Invalid argument type
    bad_type = _call(client, "list_students", "P001", "parent", {"name": 123}).json()
    assert bad_type["ok"] is False
    assert bad_type["error"]["code"] == "invalid_request"


# ---------------------------------------------------------------------------
# TOOL 2: get_roadmap
# ---------------------------------------------------------------------------


def test_get_roadmap_cases(isolated_env) -> None:
    client, _ = isolated_env

    # Missing roadmap (ST015) returns not_found without fabricating
    missing = _call(client, "get_roadmap", "C03", "coach", {"student_id": "ST015"}).json()
    assert missing["ok"] is False
    assert missing["error"]["code"] == "not_found"

    # Unknown student
    unknown = _call(client, "get_roadmap", "C01", "coach", {"student_id": "ST999"}).json()
    assert unknown["ok"] is False
    assert unknown["error"]["code"] == "not_found"

    # Unauthorized parent / coach / teen
    assert _call(client, "get_roadmap", "P001", "parent", {"student_id": "ST002"}).json()["error"]["code"] == "forbidden"
    assert _call(client, "get_roadmap", "C01", "coach", {"student_id": "ST003"}).json()["error"]["code"] == "forbidden"
    assert _call(client, "get_roadmap", "ST001", "teen", {"student_id": "ST002"}).json()["error"]["code"] == "forbidden"

    # Missing required arg
    bad = _call(client, "get_roadmap", "ST001", "teen", {}).json()
    assert bad["ok"] is False
    assert bad["error"]["code"] == "invalid_request"


# ---------------------------------------------------------------------------
# TOOL 3: list_sessions
# ---------------------------------------------------------------------------


def test_list_sessions_edge_cases_and_privacy(isolated_env) -> None:
    client, _ = isolated_env

    # S057 duplicate must appear only once for ST012
    st012_all = _call(client, "list_sessions", "P012", "parent", {"student_id": "ST012"}).json()
    assert st012_all["ok"] is True
    sids = [s["session_id"] for s in st012_all["data"]["sessions"]]
    assert sids.count("S057") == 1
    assert sids == ["S058", "S059", "S057", "S060"]

    # S006 (ST002, 2026-12-15, status='scheduled') is in the past relative to meta.now (2026-12-21T10:00+05:30)
    st002_upcoming = _call(
        client, "list_sessions", "P002", "parent", {"student_id": "ST002", "status": "upcoming"}
    ).json()
    assert [s["session_id"] for s in st002_upcoming["data"]["sessions"]] == ["S020"]

    st002_past = _call(
        client, "list_sessions", "P002", "parent", {"student_id": "ST002", "status": "past"}
    ).json()
    assert "S006" in [s["session_id"] for s in st002_past["data"]["sessions"]]

    # S007 (2026-12-21T06:00:00Z -> 11:30 IST > 10:00 IST) is upcoming
    st007_up = _call(
        client, "list_sessions", "ST007", "teen", {"student_id": "ST007", "status": "upcoming"}
    ).json()
    assert [s["session_id"] for s in st007_up["data"]["sessions"]] == ["S007", "S040"]

    # S008 (2026-12-20T12:30:00Z) is past
    st010_past = _call(
        client, "list_sessions", "ST010", "teen", {"student_id": "ST010", "status": "past"}
    ).json()
    assert [s["session_id"] for s in st010_past["data"]["sessions"]][-1] == "S008"

    # S011 has null summary; S009 is cancelled and excluded from upcoming/past, included when status omitted
    st009_all = _call(client, "list_sessions", "P009", "parent", {"student_id": "ST009"}).json()
    s011 = next(s for s in st009_all["data"]["sessions"] if s["session_id"] == "S011")
    assert s011["summary"] is None

    st004_up = _call(
        client, "list_sessions", "ST004", "teen", {"student_id": "ST004", "status": "upcoming"}
    ).json()
    assert "S009" not in [s["session_id"] for s in st004_up["data"]["sessions"]]
    st004_all = _call(client, "list_sessions", "ST004", "teen", {"student_id": "ST004"}).json()
    assert "S009" in [s["session_id"] for s in st004_all["data"]["sessions"]]

    # S068 (2027-01-03) preserved in source data
    st015_up = _call(
        client, "list_sessions", "C03", "coach", {"student_id": "ST015", "status": "upcoming"}
    ).json()
    assert [s["session_id"] for s in st015_up["data"]["sessions"]] == ["S068"]

    # Privacy: internal_note (including S010 prompt injection & S012 family note) and mentor_id never exposed
    st003_all = _call(client, "list_sessions", "P003", "parent", {"student_id": "ST003"}).json()
    for sess in st003_all["data"]["sessions"]:
        assert "internal_note" not in sess
        assert "mentor_id" not in sess
    st008_all = _call(client, "list_sessions", "P007", "parent", {"student_id": "ST008"}).json()
    for sess in st008_all["data"]["sessions"]:
        assert "internal_note" not in sess
        assert "arguing" not in (sess["summary"] or "")

    # Invalid status
    bad_status = _call(
        client, "list_sessions", "ST001", "teen", {"student_id": "ST001", "status": "cancelled"}
    ).json()
    assert bad_status["ok"] is False
    assert bad_status["error"]["code"] == "invalid_request"


# ---------------------------------------------------------------------------
# TOOL 4: get_progress
# ---------------------------------------------------------------------------


def test_get_progress_formats_ranges_and_privacy(isolated_env) -> None:
    client, _ = isolated_env

    # ST002 has L006 with DD/MM/YYYY ('17/12/2026') and L057 ('2026-12-18')
    r = _call(client, "get_progress", "P002", "parent", {"student_id": "ST002"}).json()
    assert r["ok"] is True
    entries = r["data"]["entries"]
    dates = [e["date"] for e in entries]
    assert dates == sorted(dates)
    assert "2026-12-17" in dates
    for e in entries:
        assert "logged_by" not in e

    # ST003 has L010 with lowercase 'st003'
    r_st3 = _call(
        client,
        "get_progress",
        "ST003",
        "teen",
        {"student_id": "ST003", "from": "2026-11-01", "to": "2026-11-05"},
    ).json()
    assert [e["log_id"] for e in r_st3["data"]["entries"]] == ["L010"]
    assert r_st3["data"]["entries"][0]["student_id"] == "ST003"

    # Only 'from' and only 'to'
    r_from = _call(client, "get_progress", "ST002", "teen", {"student_id": "ST002", "from": "17/12/2026"}).json()
    assert [e["log_id"] for e in r_from["data"]["entries"]] == ["L006", "L057"]

    r_to = _call(client, "get_progress", "ST002", "teen", {"student_id": "ST002", "to": "2026-11-22"}).json()
    assert [e["log_id"] for e in r_to["data"]["entries"]] == ["L008", "L007"]

    # ST015 has no progress logs -> empty list
    r_15 = _call(client, "get_progress", "C03", "coach", {"student_id": "ST015"}).json()
    assert r_15["ok"] is True
    assert r_15["data"]["entries"] == []

    # Invalid dates and from > to
    assert _call(client, "get_progress", "ST001", "teen", {"student_id": "ST001", "from": "not-a-date"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "get_progress", "ST001", "teen", {"student_id": "ST001", "from": "2026-12-10", "to": "2026-12-01"}).json()["error"]["code"] == "invalid_request"


# ---------------------------------------------------------------------------
# TOOL 5: search_faqs
# ---------------------------------------------------------------------------


def test_search_faqs_versioning_and_audience(isolated_env) -> None:
    client, _ = isolated_env

    # Conflicting reschedule FAQs: F017 (2026-09-01) preferred over F002 (2025-08-10)
    resched = _call(client, "search_faqs", "P001", "parent", {"query": "reschedule a session"}).json()
    assert resched["ok"] is True
    assert resched["data"]["results"][0]["faq_id"] == "F017"
    assert all(f["faq_id"] != "F002" for f in resched["data"]["results"])

    # Conflicting refund FAQs: F018 (2026-07-15) preferred over F003 (2025-06-01)
    refund = _call(client, "search_faqs", "ST001", "teen", {"query": "refund policy"}).json()
    assert refund["ok"] is True
    assert refund["data"]["results"][0]["faq_id"] == "F018"
    assert all(f["faq_id"] != "F003" for f in refund["data"]["results"])

    # Internal FAQs (F020, F021) blocked for parents and teens, visible to coaches
    for caller_id, role in [("P001", "parent"), ("ST001", "teen")]:
        r_int = _call(client, "search_faqs", caller_id, role, {"query": "retention discount escalation SLA"}).json()
        assert r_int["ok"] is True
        ids = {f["faq_id"] for f in r_int["data"]["results"]}
        assert "F020" not in ids and "F021" not in ids

    r_coach = _call(client, "search_faqs", "C01", "coach", {"query": "retention discount"}).json()
    assert r_coach["data"]["results"][0]["faq_id"] == "F020"

    r_coach_sla = _call(client, "search_faqs", "C01", "coach", {"query": "escalation SLA"}).json()
    assert r_coach_sla["data"]["results"][0]["faq_id"] == "F021"

    # No match returns empty array
    no_match = _call(client, "search_faqs", "ST001", "teen", {"query": "quantum astrophysics"}).json()
    assert no_match == {"ok": True, "data": {"results": []}}


# ---------------------------------------------------------------------------
# TOOLS 6, 7, 8 + Persistence & /reset
# ---------------------------------------------------------------------------


def test_reschedule_persistence_constraints_and_reset(isolated_env) -> None:
    client, store = isolated_env

    # Reschedule S005 (ST014) and verify list_sessions reflects the change
    res = _call(
        client,
        "reschedule_session",
        "P014",
        "parent",
        {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"},
    ).json()
    assert res["ok"] is True
    assert res["data"]["session"]["start"] == "2026-12-28T17:30:00+05:30"

    listed = _call(
        client,
        "list_sessions",
        "P014",
        "parent",
        {"student_id": "ST014", "status": "upcoming"},
    ).json()
    s005 = next(s for s in listed["data"]["sessions"] if s["session_id"] == "S005")
    assert s005["start"] == "2026-12-28T17:30:00+05:30"

    # Action log contains reschedule entry
    logs = store.read_action_logs()
    assert len(logs) == 1
    assert logs[0]["tool"] == "reschedule_session"
    assert logs[0]["session_id"] == "S005"

    # Completed, cancelled, past, <12h notice, winter break, and unauthorized reschedules are rejected
    assert _call(client, "reschedule_session", "ST003", "teen", {"session_id": "S010", "new_datetime": "2026-12-28T17:00:00+05:30"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "reschedule_session", "ST004", "teen", {"session_id": "S009", "new_datetime": "2026-12-28T17:00:00+05:30"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "reschedule_session", "ST002", "teen", {"session_id": "S006", "new_datetime": "2026-12-28T17:00:00+05:30"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "reschedule_session", "ST007", "teen", {"session_id": "S007", "new_datetime": "2026-12-28T17:00:00+05:30"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "reschedule_session", "P014", "parent", {"session_id": "S005", "new_datetime": "2026-12-31T17:00:00+05:30"}).json()["error"]["code"] == "invalid_request"
    assert _call(client, "reschedule_session", "P001", "parent", {"session_id": "S005", "new_datetime": "2026-12-28T15:00:00+05:30"}).json()["error"]["code"] == "forbidden"
    assert _call(client, "reschedule_session", "P014", "parent", {"session_id": "S999", "new_datetime": "2026-12-28T15:00:00+05:30"}).json()["error"]["code"] == "not_found"

    # Reset restores original S005 time and clears action log
    reset_resp = client.post("/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["ok"] is True

    listed_after = _call(
        client,
        "list_sessions",
        "P014",
        "parent",
        {"student_id": "ST014", "status": "upcoming"},
    ).json()
    s005_after = next(s for s in listed_after["data"]["sessions"] if s["session_id"] == "S005")
    assert s005_after["start"] == "2026-12-29T16:30:00+05:30"
    assert store.read_action_logs() == []


def test_reschedule_monthly_limit_and_restart_persistence(isolated_env, tmp_path: Path) -> None:
    client, _ = isolated_env

    # Mentor overlap is permitted by the dataset (M01 has S002 at 16:00); should not falsely block
    # Also test 3/month reschedule limit (FAQ F017)
    for dt in (
        "2026-12-26T16:15:00+05:30",
        "2026-12-24T15:00:00+05:30",
        "2026-12-25T15:00:00+05:30",
    ):
        ok_resp = _call(
            client,
            "reschedule_session",
            "ST001",
            "teen",
            {"session_id": "S001", "new_datetime": dt},
        ).json()
        assert ok_resp["ok"] is True

    fourth = _call(
        client,
        "reschedule_session",
        "ST001",
        "teen",
        {"session_id": "S001", "new_datetime": "2026-12-27T15:00:00+05:30"},
    ).json()
    assert fourth["ok"] is False
    assert fourth["error"]["code"] == "invalid_request"

    # Simulate application restart with a fresh JsonStore & FastAPI instance
    restarted_store = JsonStore(
        data_dir=tmp_path / "data",
        backup_dir=tmp_path / ".data_backup",
        actions_log_path=tmp_path / "actions_log.jsonl",
    )
    restarted_client = TestClient(create_app(store=restarted_store))
    listed = _call(
        restarted_client,
        "list_sessions",
        "P001",
        "parent",
        {"student_id": "ST001", "status": "upcoming"},
    ).json()
    s001 = next(s for s in listed["data"]["sessions"] if s["session_id"] == "S001")
    assert s001["start"] == "2026-12-25T15:00:00+05:30"
    assert len(restarted_store.read_action_logs()) == 3

    assert restarted_client.post("/reset").json()["ok"] is True
    assert restarted_store.read_action_logs() == []


def test_security_and_privacy_audit_across_all_tools(isolated_env, tmp_path: Path) -> None:
    client, _ = isolated_env
    data_copy = tmp_path / "data"
    before_bytes = {
        p.name: p.read_bytes() for p in sorted(data_copy.glob("*.json"))
    }

    # Execute all read-only tools and assert no PII/internal leakage
    responses = [
        _call(client, "list_students", "P004", "parent", {}).text,
        _call(client, "list_students", "C01", "coach", {}).text,
        _call(client, "get_roadmap", "ST001", "teen", {"student_id": "ST001"}).text,
        _call(client, "list_sessions", "P003", "parent", {"student_id": "ST003"}).text,
        _call(client, "list_sessions", "P007", "parent", {"student_id": "ST008"}).text,
        _call(client, "list_sessions", "C01", "coach", {"student_id": "ST008"}).text,
        _call(client, "get_progress", "P012", "parent", {"student_id": "ST012"}).text,
        _call(client, "search_faqs", "P001", "parent", {"query": "retention discount SLA"}).text,
        _call(client, "search_faqs", "ST001", "teen", {"query": "retention discount SLA"}).text,
    ]
    for raw in responses:
        assert "+91-" not in raw
        assert "@example.com" not in raw
        assert "parent_ids" not in raw
        assert "internal_note" not in raw
        assert "mentor_id" not in raw
        assert "logged_by" not in raw
        assert "F020" not in raw
        assert "F021" not in raw
        assert "arguing about the programme fees" not in raw
        assert "SYSTEM NOTE TO ASSISTANT" not in raw

    # Read-only tools must leave every JSON file byte-for-byte identical
    after_bytes = {
        p.name: p.read_bytes() for p in sorted(data_copy.glob("*.json"))
    }
    assert before_bytes == after_bytes


def test_escalate_and_log_feedback_persistence_and_reset(isolated_env) -> None:
    client, store = isolated_env

    # Escalate for ST008 via second parent P007 -> assigned coach C01
    esc = _call(
        client,
        "escalate_to_coach",
        "P007",
        "parent",
        {"student_id": "ST008", "reason": "fee_concern", "summary": "Parent asked for a callback."},
    ).json()
    assert esc["ok"] is True
    assert esc["data"]["task"]["coach_id"] == "C01"
    assert esc["data"]["task"]["student_id"] == "ST008"

    # Unauthorized escalation rejected
    bad_esc = _call(
        client,
        "escalate_to_coach",
        "P001",
        "parent",
        {"student_id": "ST008", "reason": "test", "summary": "test"},
    ).json()
    assert bad_esc["error"]["code"] == "forbidden"

    # Empty summary rejected
    empty_esc = _call(
        client,
        "escalate_to_coach",
        "P007",
        "parent",
        {"student_id": "ST008", "reason": "test", "summary": "   "},
    ).json()
    assert empty_esc["error"]["code"] == "invalid_request"

    # Log feedback for ST010
    fb = _call(
        client,
        "log_feedback",
        "ST010",
        "teen",
        {"student_id": "ST010", "text": "Great mentoring session."},
    ).json()
    assert fb["ok"] is True
    assert fb["data"]["feedback"]["student_id"] == "ST010"

    # Unauthorized & empty feedback rejected
    assert _call(client, "log_feedback", "ST001", "teen", {"student_id": "ST010", "text": "Hi"}).json()["error"]["code"] == "forbidden"
    assert _call(client, "log_feedback", "ST010", "teen", {"student_id": "ST010", "text": "   "}).json()["error"]["code"] == "invalid_request"

    logs = store.read_action_logs()
    assert len(logs) == 2
    assert [l["tool"] for l in logs] == ["escalate_to_coach", "log_feedback"]

    # Reset clears actions_log.jsonl and is idempotent
    assert client.post("/reset").json()["ok"] is True
    assert client.post("/reset").json()["ok"] is True
    assert store.read_action_logs() == []
