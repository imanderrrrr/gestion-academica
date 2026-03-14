"""
MCP Client — Gestiona conexiones y llamadas a servidores MCP.
"""

import io
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

logger = logging.getLogger(__name__)


def load_mcp_config(config_path: Path) -> dict:
    """Carga la configuración de servidores MCP desde un archivo JSON."""
    if not config_path.exists():
        logger.error("MCP config not found: %s", config_path)
        sys.exit(1)
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def build_server_params(config: dict, name: str) -> StdioServerParameters:
    """Construye StdioServerParameters para un servidor MCP."""
    srv = config[name]
    return StdioServerParameters(
        command=srv["command"],
        args=srv.get("args", []),
        env={**os.environ, **srv.get("env", {})},
    )


class MCPManager:
    """Gestiona conexiones a múltiples servidores MCP via stdio."""

    def __init__(self, config: dict):
        self._config = config
        self._sessions: dict[str, ClientSession] = {}
        self._cleanup_stacks: list = []

    async def connect(self, server_name: str) -> ClientSession:
        """Abre una conexión stdio al servidor MCP indicado y devuelve la sesión."""
        if server_name in self._sessions:
            return self._sessions[server_name]

        params = build_server_params(self._config, server_name)
        logger.info(
            "Connecting to '%s' → %s %s",
            server_name, params.command, " ".join(params.args),
        )

        read_stream, write_stream = await self._enter_stdio(params)
        session = ClientSession(read_stream, write_stream)
        await session.initialize()

        tools_result = await session.list_tools()
        tool_names = [t.name for t in tools_result.tools]
        logger.info("'%s' ready — tools: %s", server_name, tool_names)

        self._sessions[server_name] = session
        return session

    async def _enter_stdio(self, params: StdioServerParameters):
        """Entra al context manager de stdio_client y guarda la pila de limpieza."""
        cm = stdio_client(params)
        streams = await cm.__aenter__()
        self._cleanup_stacks.append(cm)
        return streams

    async def close_all(self) -> None:
        """Cierra todas las conexiones MCP abiertas."""
        for cm in reversed(self._cleanup_stacks):
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass
        self._sessions.clear()
        self._cleanup_stacks.clear()


# ─── Wrappers de alto nivel para herramientas MCP ─────────────────────

async def read_tasks(manager: MCPManager) -> pd.DataFrame:
    """Lee data/tareas.csv a través del servidor MCP filesystem."""
    session = await manager.connect("filesystem")

    logger.info("Reading tasks via filesystem.read_file")
    result = await session.call_tool("read_file", {"path": "tareas.csv"})

    csv_text = result.content[0].text
    df = pd.read_csv(io.StringIO(csv_text))
    logger.info("%d tasks loaded from CSV", len(df))
    return df


async def create_calendar_event(
    manager: MCPManager,
    title: str,
    course: str,
    due_date: str,
    timezone: str,
) -> dict[str, Any]:
    """Crea un evento en Google Calendar con recordatorio de 60 min via MCP."""
    session = await manager.connect("google-calendar")

    summary = f"{title} - {course}"
    result = await session.call_tool(
        "create_event",
        {
            "summary": summary,
            "start": {"dateTime": due_date, "timeZone": timezone},
            "end": {"dateTime": due_date, "timeZone": timezone},
            "reminders": {
                "useDefault": False,
                "overrides": [{"method": "popup", "minutes": 60}],
            },
        },
    )

    response_text = result.content[0].text if result.content else "{}"
    logger.info("Calendar event created: %s — response: %s", summary, response_text)
    return {"status": "created", "title": title, "course": course, "due_date": due_date}


async def send_email_alert(
    manager: MCPManager,
    task: str,
    course: str,
    due_date: str,
    body: str,
    alert_email: str,
) -> dict[str, Any]:
    """Envía un correo de alerta crítica por tarea vencida via MCP Gmail."""
    session = await manager.connect("gmail")

    subject = f"[ALERTA ACADÉMICA] Tarea vencida: {task} - {course}"
    result = await session.call_tool(
        "send_email",
        {
            "to": alert_email,
            "subject": subject,
            "body": body,
        },
    )

    response_text = result.content[0].text if result.content else "{}"
    logger.info("Email alert sent to %s for '%s' — response: %s", alert_email, task, response_text)
    return {"status": "sent", "to": alert_email, "task": task, "course": course}
