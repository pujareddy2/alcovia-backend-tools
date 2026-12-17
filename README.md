# Alcovia SDE Intern Take-Home

Tool-layer HTTP backend for the Alcovia teen-mentoring assistant ([ASSIGNMENT.md](ASSIGNMENT.md)).

**Tech Stack:** Python 3.11, FastAPI, Pydantic v2, Uvicorn, Pytest, JSON file storage (`data/` + `actions_log.jsonl`).

## Run & Test

Start locally with one command:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Production startup (used in [render.yaml](render.yaml)): uses `$PORT` and `ALCOVIA_STORAGE_DIR=/var/data` (seeded automatically from `data/` on first boot without overwriting persisted changes).

Run tests:

```bash
python -m pytest -v
```

## Endpoints

| Method & Path | Purpose |
| :--- | :--- |
| `GET /` | Basic service status |
| `GET /health` | Verifies all 9 JSON datasets and `meta.json` clock (`2026-12-21T10:00:00+05:30`) |
| `GET /tools` | AI-readable list of all 8 tools with descriptions and JSON argument schemas |
| `POST /tools/{tool_name}` | Invoke `list_students`, `get_roadmap`, `list_sessions`, `get_progress`, `search_faqs`, `reschedule_session`, `escalate_to_coach`, or `log_feedback` |
| `POST /reset` | Restore original dataset backups and clear `actions_log.jsonl` |
| `GET /docs` | Interactive Swagger / OpenAPI documentation |

Example request (`POST /tools/list_sessions`):

```json
{
  "caller_id": "ST001",
  "role": "teen",
  "args": { "student_id": "ST001", "status": "upcoming" }
}
```

## Dataset Findings & Design Decisions

* **Reference Clock:** All time checks use `meta.json` (`2026-12-21T10:00:00+05:30`, `Asia/Kolkata`), never the system clock. UTC timestamps (`S007`, `S008`) are converted to IST.
* **Centralized RBAC & Privacy:** `PermissionChecker` verifies `caller_id` + `role` against `students.json`, `parents.json`, and `coaches.json` (including `P004` with 2 children and `ST008` with 2 parents). `internal_note` (including `S010`'s prompt injection and `S012`'s sensitive note), `mentor_id`, `logged_by`, PII (`phone`, `email`, `parent_ids`), and `internal` FAQs (`F020`, `F021`) are withheld from unauthorized callers.
* **Messy-Data Handling Without Mutating Source Files:** Duplicate `S057` is deduplicated on read; `ST011` (`" aarav khanna"`) and `L010` (`"st003"`) are normalized for matching; `DD/MM/YYYY` progress dates (`L006`, `L023`, `L042`) are normalized to `YYYY-MM-DD`; missing `ST015` roadmap returns `not_found`.
* **FAQ & Reschedule Policies:** `search_faqs` resolves duplicate questions by newest `updated_at` (`F017` over `F002`, `F018` over `F003`). `reschedule_session` rejects completed/cancelled/past sessions, enforces 12-hour notice and 3 reschedules/month (`F017`), and blocks 30 Dec–3 Jan (`F016`).
* **Atomic Persistence & Reset:** `JsonStore` snapshots `data/` to `.data_backup/`, persists via atomic `os.replace`, logs actions to `actions_log.jsonl`, and restores cleanly on `POST /reset`.
