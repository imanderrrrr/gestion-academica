"""
Tests for mcp_client — verifies MCP tool calls are invoked correctly.
Uses unittest.mock to simulate MCP server sessions.
"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from agent.mcp_client import (
    MCPManager,
    create_calendar_event,
    load_mcp_config,
    read_tasks,
    send_email_alert,
)

FIXTURES = Path(__file__).parent / "fixtures"


# ─── Helper: fake MCP session ────────────────────────────────────────

def make_fake_session(text_response: str = "ok") -> AsyncMock:
    """Creates a mock ClientSession that returns text_response from call_tool."""
    session = AsyncMock()
    content_item = MagicMock()
    content_item.text = text_response
    result = MagicMock()
    result.content = [content_item]
    session.call_tool = AsyncMock(return_value=result)

    # list_tools for connect()
    tool = MagicMock()
    tool.name = "mock_tool"
    tools_result = MagicMock()
    tools_result.tools = [tool]
    session.list_tools = AsyncMock(return_value=tools_result)
    session.initialize = AsyncMock()

    return session


def make_manager_with_session(session: AsyncMock) -> MCPManager:
    """Creates an MCPManager that always returns the given session."""
    manager = MCPManager(config={})
    # Bypass real connections by pre-populating sessions
    manager._sessions = {
        "filesystem": session,
        "google-calendar": session,
        "gmail": session,
    }
    return manager


# ─── Config loading ──────────────────────────────────────────────────

class TestLoadMCPConfig:
    def test_loads_valid_json(self, tmp_path):
        cfg_file = tmp_path / "mcp.json"
        cfg_file.write_text('{"filesystem": {"command": "echo", "args": []}}')
        config = load_mcp_config(cfg_file)
        assert "filesystem" in config

    def test_exits_on_missing_file(self, tmp_path):
        with pytest.raises(SystemExit):
            load_mcp_config(tmp_path / "nonexistent.json")


# ─── read_tasks via MCP ──────────────────────────────────────────────

class TestReadTasks:
    def test_read_tasks_calls_read_file(self):
        csv_content = (FIXTURES / "test_tasks.csv").read_text(encoding="utf-8")
        session = make_fake_session(csv_content)
        manager = make_manager_with_session(session)

        df = asyncio.get_event_loop().run_until_complete(read_tasks(manager))

        session.call_tool.assert_called_once_with("read_file", {"path": "tareas.csv"})
        assert isinstance(df, pd.DataFrame)
        assert len(df) == 3

    def test_read_tasks_returns_correct_columns(self):
        csv_content = (FIXTURES / "test_tasks.csv").read_text(encoding="utf-8")
        session = make_fake_session(csv_content)
        manager = make_manager_with_session(session)

        df = asyncio.get_event_loop().run_until_complete(read_tasks(manager))
        assert "Tarea" in df.columns
        assert "Fecha_Entrega" in df.columns


# ─── create_calendar_event via MCP ───────────────────────────────────

class TestCreateCalendarEvent:
    def test_calls_create_event_tool(self):
        session = make_fake_session('{"id": "evt123"}')
        manager = make_manager_with_session(session)

        result = asyncio.get_event_loop().run_until_complete(
            create_calendar_event(
                manager,
                title="Proyecto Final",
                course="Sistemas AI",
                due_date="2026-03-10T18:00:00-06:00",
                timezone="America/Guatemala",
            )
        )

        session.call_tool.assert_called_once()
        call_args = session.call_tool.call_args
        assert call_args[0][0] == "create_event"
        assert "Proyecto Final - Sistemas AI" in call_args[0][1]["summary"]
        assert result["status"] == "created"

    def test_includes_reminder(self):
        session = make_fake_session("{}")
        manager = make_manager_with_session(session)

        asyncio.get_event_loop().run_until_complete(
            create_calendar_event(manager, "T", "C", "2026-01-01T00:00:00", "UTC")
        )

        payload = session.call_tool.call_args[0][1]
        assert payload["reminders"]["overrides"][0]["minutes"] == 60


# ─── send_email_alert via MCP ────────────────────────────────────────

class TestSendEmailAlert:
    def test_calls_send_email_tool(self):
        session = make_fake_session('{"id": "msg456"}')
        manager = make_manager_with_session(session)

        result = asyncio.get_event_loop().run_until_complete(
            send_email_alert(
                manager,
                task="Informe",
                course="Redes",
                due_date="2026-03-01T23:59:00-06:00",
                body="Alert body text",
                alert_email="test@example.com",
            )
        )

        session.call_tool.assert_called_once()
        call_args = session.call_tool.call_args
        assert call_args[0][0] == "send_email"
        assert call_args[0][1]["to"] == "test@example.com"
        assert "Informe" in call_args[0][1]["subject"]
        assert result["status"] == "sent"

    def test_email_body_is_passed(self):
        session = make_fake_session("{}")
        manager = make_manager_with_session(session)

        asyncio.get_event_loop().run_until_complete(
            send_email_alert(manager, "T", "C", "2026-01-01", "MY BODY", "a@b.com")
        )

        payload = session.call_tool.call_args[0][1]
        assert payload["body"] == "MY BODY"
