"""Tests for date/time parsing, meta.json clock, and FastAPI health endpoints."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import (
    format_iso_date,
    get_reference_now,
    parse_datetime_ist,
    parse_flexible_date,
)
from app.main import create_app
from app.storage.json_store import JsonStore


def test_meta_reference_now() -> None:
    store = JsonStore()
    now = store.get_reference_now()
    assert now == datetime(2026, 12, 21, 10, 0, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))


def test_date_and_timestamp_formats() -> None:
    # IST offset
    dt_ist = parse_datetime_ist("2026-12-22T18:00:00+05:30")
    assert dt_ist.hour == 18

    # UTC 'Z' converted to IST (S007: 06:00Z -> 11:30+05:30, after meta now 10:00+05:30)
    dt_utc = parse_datetime_ist("2026-12-21T06:00:00Z")
    assert dt_utc.hour == 11 and dt_utc.minute == 30
    assert dt_utc > get_reference_now(JsonStore().load("meta"))

    # ISO and DD/MM/YYYY dates from progress_logs.json
    assert parse_flexible_date("2026-11-06") == date(2026, 11, 6)
    assert parse_flexible_date("17/12/2026") == date(2026, 12, 17)
    assert format_iso_date("09/11/2026") == "2026-11-09"

    with pytest.raises(ValueError):
        parse_datetime_ist("2026-12-21T10:00:00")


def test_root_and_health_endpoints() -> None:
    client = TestClient(create_app())

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert root_resp.json() == {
        "status": "ok",
        "service": "alcovia-tools-backend",
        "version": "0.1.0",
    }

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    payload = health_resp.json()
    assert payload["status"] == "healthy"
    assert payload["timezone"] == "Asia/Kolkata"
    assert payload["reference_now"] == "2026-12-21T10:00:00+05:30"
    assert payload["datasets"]["students"] == 15
    assert payload["datasets"]["sessions"] == 69
