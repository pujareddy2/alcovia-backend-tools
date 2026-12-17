"""Tests for production ALCOVIA_STORAGE_DIR seeding, restart persistence, and reset."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app


def test_persistent_storage_dir_bootstraps_and_survives_restarts(
    monkeypatch, tmp_path: Path
) -> None:
    persistent_root = tmp_path / "var_data"
    monkeypatch.setenv("ALCOVIA_STORAGE_DIR", str(persistent_root))

    # First boot: empty persistent disk is seeded with all 9 datasets, backups, and empty log
    app1 = create_app()
    client1 = TestClient(app1)

    health = client1.get("/health")
    assert health.status_code == 200
    assert health.json()["datasets"]["students"] == 15
    assert (persistent_root / "data" / "sessions.json").exists()
    assert (persistent_root / ".data_backup" / "sessions.json").exists()
    assert (persistent_root / "actions_log.jsonl").exists()

    # Mutate via reschedule_session + log_feedback
    resched = client1.post(
        "/tools/reschedule_session",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"session_id": "S005", "new_datetime": "2026-12-28T17:30:00+05:30"},
        },
    )
    assert resched.status_code == 200
    assert resched.json()["ok"] is True

    fb = client1.post(
        "/tools/log_feedback",
        json={
            "caller_id": "ST010",
            "role": "teen",
            "args": {"student_id": "ST010", "text": "Persistent feedback check"},
        },
    )
    assert fb.status_code == 200
    assert fb.json()["ok"] is True

    # Second boot (simulates Render restart): bootstrap() must NOT overwrite modified data or logs
    app2 = create_app()
    client2 = TestClient(app2)
    listed = client2.post(
        "/tools/list_sessions",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"student_id": "ST014", "status": "upcoming"},
        },
    )
    assert listed.status_code == 200
    s005 = next(s for s in listed.json()["data"]["sessions"] if s["session_id"] == "S005")
    assert s005["start"] == "2026-12-28T17:30:00+05:30"
    assert len(app2.state.store.read_action_logs()) == 2

    # /reset restores original S005 time from persistent backup and clears action log
    reset_resp = client2.post("/reset")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["ok"] is True

    listed_after = client2.post(
        "/tools/list_sessions",
        json={
            "caller_id": "P014",
            "role": "parent",
            "args": {"student_id": "ST014", "status": "upcoming"},
        },
    )
    s005_after = next(
        s for s in listed_after.json()["data"]["sessions"] if s["session_id"] == "S005"
    )
    assert s005_after["start"] == "2026-12-29T16:30:00+05:30"
    assert app2.state.store.read_action_logs() == []
