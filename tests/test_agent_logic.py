"""
Tests for agent_logic — business rules, date parsing, state management.
"""

import json
import asyncio
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from zoneinfo import ZoneInfo

from agent.agent_logic import (
    decide_action,
    load_state,
    parse_dates,
    process_tasks,
    save_state,
    task_key,
    generate_alert_email,
)

TZ = ZoneInfo("America/Guatemala")
FIXTURES = Path(__file__).parent / "fixtures"


# ─── CSV parsing ─────────────────────────────────────────────────────

class TestCSVParsing:
    def test_read_csv_fixture(self):
        df = pd.read_csv(FIXTURES / "test_tasks.csv")
        assert len(df) == 3
        assert list(df.columns) == ["Tarea", "Curso", "Fecha_Entrega", "Estado"]

    def test_parse_dates_creates_aware_datetimes(self):
        df = pd.read_csv(FIXTURES / "test_tasks.csv")
        df = parse_dates(df, TZ)
        for dt in df["Fecha_Entrega"]:
            assert isinstance(dt, datetime)
            assert dt.tzinfo is not None

    def test_parse_dates_iso8601(self):
        df = pd.DataFrame({
            "Tarea": ["T1"],
            "Curso": ["C1"],
            "Fecha_Entrega": ["2026-03-10T18:00:00"],
            "Estado": ["Pendiente"],
        })
        df = parse_dates(df, TZ)
        assert df["Fecha_Entrega"].iloc[0].year == 2026
        assert df["Fecha_Entrega"].iloc[0].month == 3
        assert df["Fecha_Entrega"].iloc[0].hour == 18


# ─── Decision logic ─────────────────────────────────────────────────

class TestDecideAction:
    def setup_method(self):
        self.now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)

    def test_pending_future_returns_calendar(self):
        future = datetime(2099, 12, 31, 23, 59, 0, tzinfo=TZ)
        assert decide_action("Pendiente", future, self.now) == "calendar"

    def test_pending_past_returns_email(self):
        past = datetime(2020, 1, 1, 8, 0, 0, tzinfo=TZ)
        assert decide_action("Pendiente", past, self.now) == "email"

    def test_delivered_returns_skip(self):
        future = datetime(2099, 12, 31, 23, 59, 0, tzinfo=TZ)
        assert decide_action("Entregado", future, self.now) == "skip"

    def test_unknown_status_returns_skip(self):
        future = datetime(2099, 12, 31, 23, 59, 0, tzinfo=TZ)
        assert decide_action("Desconocido", future, self.now) == "skip"


# ─── Task key ────────────────────────────────────────────────────────

class TestTaskKey:
    def test_unique_key_format(self):
        row = pd.Series({
            "Tarea": "Proyecto Final",
            "Curso": "Sistemas AI",
            "Fecha_Entrega": "2026-03-10T18:00:00",
        })
        assert task_key(row) == "Proyecto Final|Sistemas AI|2026-03-10T18:00:00"


# ─── State management ───────────────────────────────────────────────

class TestState:
    def test_load_state_missing_file(self, tmp_path):
        state = load_state(tmp_path / "nonexistent.json")
        assert state == {"processed_tasks": []}

    def test_save_and_load_state(self, tmp_path):
        path = tmp_path / "state.json"
        save_state({"processed_tasks": ["a|b|c"]}, path)
        state = load_state(path)
        assert "a|b|c" in state["processed_tasks"]

    def test_save_creates_directories(self, tmp_path):
        path = tmp_path / "sub" / "dir" / "state.json"
        save_state({"processed_tasks": []}, path)
        assert path.exists()


# ─── Gemini fallback ─────────────────────────────────────────────────

class TestGeminiFallback:
    def test_no_api_key_uses_fallback(self):
        body = generate_alert_email("T1", "C1", "2026-01-01", api_key="")
        assert "ALERT" in body
        assert "T1" in body
        assert "C1" in body


# ─── Process tasks integration ───────────────────────────────────────

class TestProcessTasks:
    @pytest.fixture
    def sample_df(self):
        df = pd.read_csv(FIXTURES / "test_tasks.csv")
        return parse_dates(df, TZ)

    def test_pending_future_triggers_calendar(self, sample_df, tmp_path):
        now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)
        state_path = tmp_path / "state.json"
        calendar_calls = []
        email_calls = []

        async def on_cal(t, c, d):
            calendar_calls.append((t, c, d))

        async def on_email(t, c, d):
            email_calls.append((t, c, d))

        counters = asyncio.get_event_loop().run_until_complete(
            process_tasks(
                sample_df,
                now=now,
                state_path=state_path,
                processed=set(),
                on_calendar=on_cal,
                on_email=on_email,
            )
        )

        assert counters["events_created"] == 1
        assert calendar_calls[0][0] == "Tarea Futura"

    def test_pending_past_triggers_email(self, sample_df, tmp_path):
        now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)
        state_path = tmp_path / "state.json"
        calendar_calls = []
        email_calls = []

        async def on_cal(t, c, d):
            calendar_calls.append((t, c, d))

        async def on_email(t, c, d):
            email_calls.append((t, c, d))

        counters = asyncio.get_event_loop().run_until_complete(
            process_tasks(
                sample_df,
                now=now,
                state_path=state_path,
                processed=set(),
                on_calendar=on_cal,
                on_email=on_email,
            )
        )

        assert counters["alerts_sent"] == 1
        assert email_calls[0][0] == "Tarea Vencida"

    def test_delivered_task_is_skipped(self, sample_df, tmp_path):
        now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)
        state_path = tmp_path / "state.json"

        async def noop(*a):
            pass

        counters = asyncio.get_event_loop().run_until_complete(
            process_tasks(
                sample_df,
                now=now,
                state_path=state_path,
                processed=set(),
                on_calendar=noop,
                on_email=noop,
            )
        )

        # 1 delivered + 0 already-processed = 1 skip
        assert counters["skipped"] == 1

    def test_duplicate_task_is_skipped(self, sample_df, tmp_path):
        now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)
        state_path = tmp_path / "state.json"

        # Build the key the same way task_key does (uses str(datetime))
        future_row = sample_df.iloc[0]
        key = task_key(future_row)
        already = {key}

        async def noop(*a):
            pass

        counters = asyncio.get_event_loop().run_until_complete(
            process_tasks(
                sample_df,
                now=now,
                state_path=state_path,
                processed=already,
                on_calendar=noop,
                on_email=noop,
            )
        )

        # 1 delivered + 1 already-processed = 2 skipped
        assert counters["skipped"] == 2
        # The overdue one still fires
        assert counters["alerts_sent"] == 1

    def test_state_persisted_after_processing(self, sample_df, tmp_path):
        now = datetime(2026, 3, 13, 12, 0, 0, tzinfo=TZ)
        state_path = tmp_path / "state.json"

        async def noop(*a):
            pass

        asyncio.get_event_loop().run_until_complete(
            process_tasks(
                sample_df,
                now=now,
                state_path=state_path,
                processed=set(),
                on_calendar=noop,
                on_email=noop,
            )
        )

        state = load_state(state_path)
        assert len(state["processed_tasks"]) == 2  # future + overdue (not delivered)
