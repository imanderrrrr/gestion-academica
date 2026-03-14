"""
Agente de Gestión Académica con MCP y Google AI SDK
====================================================
Entry point — orchestration only.
Business logic lives in agent_logic.py.
MCP connections live in mcp_client.py.
"""

import asyncio
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from zoneinfo import ZoneInfo

from agent.agent_logic import (
    generate_alert_email,
    load_state,
    parse_dates,
    process_tasks,
)
from agent.mcp_client import (
    MCPManager,
    create_calendar_event,
    load_mcp_config,
    read_tasks,
    send_email_alert,
)

# ─── Paths ────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = PROJECT_ROOT / "logs" / "agent_state.json"
ENV_PATH = PROJECT_ROOT / ".env"
MCP_CONFIG_PATH = PROJECT_ROOT / "mcp_servers.json"
LOG_PATH = PROJECT_ROOT / "logs" / "agent.log"

# ─── Environment ─────────────────────────────────────────────────────
load_dotenv(dotenv_path=ENV_PATH)

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
ALERT_EMAIL = os.getenv("ALERT_EMAIL", "")
TIMEZONE = os.getenv("TIMEZONE", "America/Guatemala")
TZ = ZoneInfo(TIMEZONE)

# ─── Logging ─────────────────────────────────────────────────────────
LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_PATH, encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ─── Agent ────────────────────────────────────────────────────────────

async def run_agent() -> dict[str, int]:
    """Punto de entrada del agente autónomo. Returns counters dict."""

    logger.info("=" * 60)
    logger.info("  Agente de Gestión Académica con MCP y Google AI SDK")
    logger.info("=" * 60)
    logger.info("  Timezone : %s", TIMEZONE)
    logger.info("  Email    : %s", ALERT_EMAIL)
    logger.info("  Gemini   : %s", "Configured" if GOOGLE_API_KEY else "Fallback mode")
    logger.info("=" * 60)

    mcp_config = load_mcp_config(MCP_CONFIG_PATH)
    manager = MCPManager(mcp_config)

    try:
        # 1. Read tasks via MCP Filesystem
        df = await read_tasks(manager)

        # 2. Parse dates
        df = parse_dates(df, TZ)

        now = datetime.now(tz=TZ)
        logger.info("Current time (%s): %s", TIMEZONE, now.isoformat())

        # 3. Load anti-duplicate state
        state = load_state(STATE_PATH)
        processed = set(state["processed_tasks"])

        # 4. Callbacks for MCP actions
        async def on_calendar(title: str, course: str, due_iso: str) -> None:
            await create_calendar_event(manager, title, course, due_iso, TIMEZONE)

        async def on_email(task: str, course: str, due_iso: str) -> None:
            body = generate_alert_email(task, course, due_iso, GOOGLE_API_KEY)
            await send_email_alert(manager, task, course, due_iso, body, ALERT_EMAIL)

        # 5. Process
        counters = await process_tasks(
            df,
            now=now,
            state_path=STATE_PATH,
            processed=processed,
            on_calendar=on_calendar,
            on_email=on_email,
        )

        # 6. Summary
        logger.info("=" * 60)
        logger.info("  AGENT SUMMARY")
        logger.info("=" * 60)
        logger.info("  Total tasks       : %d", len(df))
        logger.info("  Events created    : %d", counters["events_created"])
        logger.info("  Alerts sent       : %d", counters["alerts_sent"])
        logger.info("  Skipped           : %d", counters["skipped"])
        logger.info("  State saved to    : %s", STATE_PATH)
        logger.info("=" * 60)

        return counters

    finally:
        await manager.close_all()


# ─── Entrypoint ───────────────────────────────────────────────────────
if __name__ == "__main__":
    asyncio.run(run_agent())
