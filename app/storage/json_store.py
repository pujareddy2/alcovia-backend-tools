"""Centralized, thread-safe JSON storage with atomic writes and dataset backups."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.config import (
    ACTIONS_LOG_PATH,
    BACKUP_DIR,
    DATA_DIR,
    DATA_FILES,
    get_reference_now,
)


class StorageError(Exception):
    """Base exception for storage failures."""


class UnknownDatasetError(StorageError):
    """Raised when an unrecognized dataset key is requested."""


class DataFileNotFoundError(StorageError):
    """Raised when a required JSON file is missing from disk."""


class InvalidDataFileError(StorageError):
    """Raised when a JSON file cannot be parsed or serialized."""


class JsonStore:
    """Thread-safe JSON file store supporting backups, atomic saves, and action logs."""

    def __init__(
        self,
        data_dir: Path = DATA_DIR,
        backup_dir: Path = BACKUP_DIR,
        actions_log_path: Path = ACTIONS_LOG_PATH,
        seed_dir: Path | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.backup_dir = Path(backup_dir)
        self.actions_log_path = Path(actions_log_path)
        self.seed_dir = Path(seed_dir) if seed_dir is not None else None
        self._lock = threading.RLock()
        self._datasets: dict[str, Path] = {
            name: self.data_dir / path.name for name, path in DATA_FILES.items()
        }

    def bootstrap(self) -> None:
        """Seed an empty persistent storage directory from bundled data without overwriting state."""
        with self._lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            self.actions_log_path.parent.mkdir(parents=True, exist_ok=True)

            if self.seed_dir is not None and self.seed_dir.resolve() != self.data_dir.resolve():
                for target in self._datasets.values():
                    seed_file = self.seed_dir / target.name
                    if not seed_file.exists():
                        raise DataFileNotFoundError(
                            f"Seed dataset file not found: {seed_file}"
                        )
                    if not target.exists():
                        shutil.copy2(seed_file, target)
                    backup_file = self.backup_dir / target.name
                    if not backup_file.exists():
                        shutil.copy2(seed_file, backup_file)

            if not self.actions_log_path.exists():
                self._atomic_write_text(self.actions_log_path, "")

    @property
    def dataset_names(self) -> tuple[str, ...]:
        """Return all configured dataset keys."""
        return tuple(self._datasets.keys())

    def get_path(self, name: str) -> Path:
        """Resolve the filesystem path for a configured dataset name."""
        if name not in self._datasets:
            raise UnknownDatasetError(f"Unknown dataset: {name!r}")
        return self._datasets[name]

    def load(self, name: str) -> Any:
        """Load and parse a JSON dataset from disk."""
        path = self.get_path(name)
        with self._lock:
            if not path.exists():
                raise DataFileNotFoundError(f"Dataset file not found: {path}")
            try:
                with path.open("r", encoding="utf-8") as fh:
                    return json.load(fh)
            except json.JSONDecodeError as exc:
                raise InvalidDataFileError(
                    f"Invalid JSON in dataset {name!r} ({path}): {exc}"
                ) from exc
            except OSError as exc:
                raise StorageError(f"Failed to read dataset {name!r}: {exc}") from exc

    def save(self, name: str, data: Any) -> None:
        """Atomically persist updated JSON data after ensuring an original backup exists."""
        path = self.get_path(name)
        with self._lock:
            self.ensure_backup(name)
            self._atomic_write_json(path, data)

    def update(self, name: str, updater: Callable[[Any], Any]) -> Any:
        """Atomically load, transform, and persist a JSON dataset."""
        with self._lock:
            current = self.load(name)
            updated = updater(current)
            self.save(name, updated)
            return updated

    def ensure_backup(self, name: str | None = None) -> None:
        """Snapshot original dataset file(s) into backup_dir if not already backed up.

        Original files in data_dir are never modified by this operation.
        """
        targets = [name] if name is not None else list(self._datasets.keys())
        with self._lock:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            for key in targets:
                src = self.get_path(key)
                if not src.exists():
                    raise DataFileNotFoundError(f"Cannot back up missing dataset: {src}")
                dst = self.backup_dir / src.name
                if not dst.exists():
                    shutil.copy2(src, dst)

    def restore_backups(self) -> list[str]:
        """Restore all backed-up datasets into data_dir atomically."""
        restored: list[str] = []
        with self._lock:
            if not self.backup_dir.exists():
                return restored
            self.data_dir.mkdir(parents=True, exist_ok=True)
            for key, target in self._datasets.items():
                backup_file = self.backup_dir / target.name
                if backup_file.exists():
                    try:
                        with backup_file.open("r", encoding="utf-8") as fh:
                            payload = json.load(fh)
                    except (json.JSONDecodeError, OSError) as exc:
                        raise InvalidDataFileError(
                            f"Corrupt backup for {key!r} ({backup_file}): {exc}"
                        ) from exc
                    self._atomic_write_json(target, payload)
                    restored.append(key)
        return restored

    def load_all_counts(self) -> dict[str, int]:
        """Verify all nine JSON datasets are readable and return their record/key counts."""
        counts: dict[str, int] = {}
        for key in self._datasets:
            payload = self.load(key)
            counts[key] = len(payload)
        return counts

    def get_reference_now(self) -> datetime:
        """Return the reference current datetime from meta.json."""
        meta = self.load("meta")
        if not isinstance(meta, dict):
            raise InvalidDataFileError("meta.json must contain a JSON object.")
        return get_reference_now(meta)

    @staticmethod
    def deduplicate_sessions(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Return sessions deduplicated by session_id without modifying sessions.json.

        sessions.json contains an exact duplicate entry for S057.
        """
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        for session in sessions:
            sid = session.get("session_id")
            if sid and sid in seen:
                continue
            if sid:
                seen.add(sid)
            unique.append(session)
        return unique

    def append_action_log(self, entry: dict[str, Any]) -> None:
        """Append a single JSON line to actions_log.jsonl safely."""
        try:
            serialized = json.dumps(entry, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise InvalidDataFileError(f"Action log entry is not JSON-serializable: {exc}") from exc

        with self._lock:
            self.actions_log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.actions_log_path.open("a", encoding="utf-8") as fh:
                fh.write(serialized + "\n")
                fh.flush()
                os.fsync(fh.fileno())

    def read_action_logs(self) -> list[dict[str, Any]]:
        """Read all logged actions from actions_log.jsonl."""
        with self._lock:
            if not self.actions_log_path.exists():
                return []
            entries: list[dict[str, Any]] = []
            with self.actions_log_path.open("r", encoding="utf-8") as fh:
                for line_no, raw_line in enumerate(fh, start=1):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        entries.append(json.loads(stripped))
                    except json.JSONDecodeError as exc:
                        raise InvalidDataFileError(
                            f"Invalid JSON on line {line_no} of {self.actions_log_path}: {exc}"
                        ) from exc
            return entries

    def clear_action_log(self) -> None:
        """Truncate actions_log.jsonl atomically."""
        with self._lock:
            self.actions_log_path.parent.mkdir(parents=True, exist_ok=True)
            self._atomic_write_text(self.actions_log_path, "")

    @staticmethod
    def _atomic_write_json(target: Path, data: Any) -> None:
        try:
            payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        except (TypeError, ValueError) as exc:
            raise InvalidDataFileError(
                f"Cannot serialize payload for {target.name}: {exc}"
            ) from exc
        JsonStore._atomic_write_text(target, payload)

    @staticmethod
    def _atomic_write_text(target: Path, content: str) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=target.parent,
                prefix=f".{target.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = tmp_file.name
                tmp_file.write(content)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, target)
        except Exception as exc:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            if isinstance(exc, StorageError):
                raise
            raise StorageError(f"Atomic write failed for {target}: {exc}") from exc
