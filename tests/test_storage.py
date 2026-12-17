"""Tests for centralized JSON storage, atomic writes, and backup/restore."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from app.config import DATA_DIR
from app.storage.json_store import (
    DataFileNotFoundError,
    InvalidDataFileError,
    JsonStore,
    UnknownDatasetError,
)


def _copy_data_dir(tmp_path: Path) -> Path:
    data_copy = tmp_path / "data"
    shutil.copytree(DATA_DIR, data_copy)
    return data_copy


def test_load_all_nine_datasets_from_real_data() -> None:
    store = JsonStore()
    counts = store.load_all_counts()
    assert set(counts.keys()) == {
        "students",
        "parents",
        "coaches",
        "roadmaps",
        "sessions",
        "progress_logs",
        "faqs",
        "meta",
        "sample_calls",
    }
    assert counts["students"] == 15
    assert counts["parents"] == 15
    assert counts["coaches"] == 3
    assert counts["roadmaps"] == 14
    assert counts["sessions"] == 69
    assert counts["progress_logs"] == 57
    assert counts["faqs"] == 24
    assert counts["meta"] == 3
    assert counts["sample_calls"] == 8


def test_deduplicate_sessions_handles_s057_without_mutating_file() -> None:
    store = JsonStore()
    raw_sessions = store.load("sessions")
    unique_sessions = store.deduplicate_sessions(raw_sessions)
    assert len(raw_sessions) == 69
    assert len(unique_sessions) == 68
    assert sum(1 for s in unique_sessions if s["session_id"] == "S057") == 1


def test_save_creates_backup_and_restore_recovers_original(tmp_path: Path) -> None:
    data_copy = _copy_data_dir(tmp_path)
    backup_dir = tmp_path / "backup"
    log_path = tmp_path / "actions_log.jsonl"
    store = JsonStore(data_dir=data_copy, backup_dir=backup_dir, actions_log_path=log_path)

    original_meta = store.load("meta")
    store.update("meta", lambda m: {**m, "note": "modified"})
    assert store.load("meta")["note"] == "modified"
    assert (backup_dir / "meta.json").exists()

    # Subsequent save must not overwrite the pristine backup
    store.update("meta", lambda m: {**m, "note": "modified-again"})
    restored = store.restore_backups()
    assert "meta" in restored
    assert store.load("meta") == original_meta


def test_missing_and_invalid_files_raise_storage_errors(tmp_path: Path) -> None:
    data_copy = _copy_data_dir(tmp_path)
    store = JsonStore(
        data_dir=data_copy,
        backup_dir=tmp_path / "backup",
        actions_log_path=tmp_path / "actions_log.jsonl",
    )

    with pytest.raises(UnknownDatasetError):
        store.load("nonexistent")

    (data_copy / "faqs.json").unlink()
    with pytest.raises(DataFileNotFoundError):
        store.load("faqs")

    (data_copy / "meta.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(InvalidDataFileError):
        store.load("meta")


def test_action_log_append_read_and_clear(tmp_path: Path) -> None:
    data_copy = _copy_data_dir(tmp_path)
    log_path = tmp_path / "actions_log.jsonl"
    store = JsonStore(data_dir=data_copy, backup_dir=tmp_path / "backup", actions_log_path=log_path)

    store.append_action_log({"tool": "log_feedback", "student_id": "ST010"})
    store.append_action_log({"tool": "escalate_to_coach", "student_id": "ST009"})

    entries = store.read_action_logs()
    assert len(entries) == 2
    assert entries[0]["tool"] == "log_feedback"

    store.clear_action_log()
    assert store.read_action_logs() == []
    assert json.dumps(entries)  # sanity
