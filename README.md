# Agente de Gestión Académica

> Autonomous AI agent for academic task management — built with **MCP** (Model Context Protocol) and **Google Gemini**.

[![CI](https://github.com/imanderrrrr/gestion-academica/actions/workflows/ci.yml/badge.svg)](https://github.com/imanderrrrr/gestion-academica/actions/workflows/ci.yml)

---

## Overview

This project implements an **autonomous agent** that reads academic tasks from a CSV dataset, analyzes due dates, creates Google Calendar events for upcoming deadlines, and sends email alerts for overdue assignments — all through real MCP server connections.

The agent uses **Google Gemini** (`gemini-2.0-flash`) to generate professional alert email content.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                      main.py                            │
│                   (Orchestrator)                        │
│  Loads config · Wires callbacks · Runs agent loop       │
└────────────┬───────────────────────┬────────────────────┘
             │                       │
     ┌───────▼───────┐       ┌───────▼────────┐
     │ agent_logic.py│       │ mcp_client.py  │
     │  (Business    │       │  (MCP Tool     │
     │   Rules)      │       │   Wrappers)    │
     │               │       │                │
     │ • decide_action│      │ • MCPManager   │
     │ • parse_dates │       │ • read_tasks   │
     │ • process_tasks│      │ • create_event │
     │ • state mgmt  │       │ • send_email   │
     │ • Gemini gen  │       │                │
     └───────────────┘       └───────┬────────┘
                                     │ stdio
                     ┌───────────────┼───────────────┐
                     │               │               │
              ┌──────▼──┐    ┌───────▼──┐    ┌───────▼──┐
              │Filesystem│    │ Calendar │    │  Gmail   │
              │MCP Server│    │MCP Server│    │MCP Server│
              └─────────┘    └──────────┘    └──────────┘
```

**Key design decisions:**

- **Separation of concerns** — Business logic (`agent_logic.py`) is fully decoupled from I/O (`mcp_client.py`) and orchestration (`main.py`).
- **Async MCP client** — `MCPManager` handles lazy connections to multiple MCP servers via stdio, with automatic cleanup.
- **Dependency injection** — `process_tasks()` receives callback coroutines, making it fully testable without touching real APIs.
- **Anti-duplicate state** — Tasks are tracked by unique key (`Tarea|Curso|Fecha_Entrega`) in a JSON file.

---

## How the Agent Works

For each task in the CSV:

```
IF Estado = "Pendiente":
    IF Fecha_Entrega > now  →  Create calendar event (60 min reminder)
    IF Fecha_Entrega < now  →  Generate email via Gemini + Send alert
IF Estado = "Entregado":
    Skip
IF already processed:
    Skip (anti-duplicate)
```

---

## MCP Integration

The agent connects to three MCP servers defined in `mcp_servers.json`:

| Server | Package | Tool Used |
|--------|---------|-----------|
| Filesystem | `@modelcontextprotocol/server-filesystem` | `read_file` |
| Google Calendar | `@anthropic/mcp-server-google-calendar` | `create_event` |
| Gmail | `@anthropic/mcp-server-gmail` | `send_email` |

Servers are launched automatically via `npx` when the agent needs them. Connections use the MCP stdio transport protocol.

---

## Project Structure

```
├── agent/
│   ├── __init__.py
│   ├── main.py              # Orchestrator / entry point
│   ├── agent_logic.py       # Business rules, state, Gemini
│   └── mcp_client.py        # MCPManager + tool wrappers
├── data/
│   └── tareas.csv           # Academic task dataset
├── logs/
│   ├── agent_state.json     # Anti-duplicate state
│   └── agent.log            # Runtime log file
├── tests/
│   ├── fixtures/
│   │   └── test_tasks.csv   # Test dataset
│   ├── test_agent_logic.py  # Business logic tests
│   └── test_mcp_client.py   # MCP client tests (mocked)
├── .github/
│   └── workflows/
│       └── ci.yml           # GitHub Actions CI pipeline
├── .env.example             # Environment variable template
├── .gitignore
├── GEMINI.md                # Agent rules and behavior spec
├── mcp_servers.json         # MCP server configuration
├── requirements.txt
└── README.md
```

---

## Installation

### Prerequisites

- Python 3.10+
- Node.js 18+ (MCP servers run via `npx`)
- Google AI Studio API key ([get one here](https://aistudio.google.com/app/apikey))
- Google OAuth credentials (for Calendar and Gmail MCP)

### Setup

```bash
# Clone the repository
git clone https://github.com/imanderrrrr/gestion-academica.git
cd gestion-academica

# Create virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your credentials
```

---

## Configuration

Edit `.env` with your values:

```env
GOOGLE_API_KEY=your_gemini_api_key
ALERT_EMAIL=your_email@gmail.com
TIMEZONE=America/Guatemala

GOOGLE_CLIENT_ID=your_oauth_client_id
GOOGLE_CLIENT_SECRET=your_oauth_client_secret
GOOGLE_REFRESH_TOKEN=your_oauth_refresh_token
```

> If `GOOGLE_API_KEY` is empty, the agent uses a fallback plain-text email body instead of Gemini.

---

## Running the Agent

```bash
python -m agent.main
```

### Example Output

```
2026-03-13 12:00:00 [INFO] agent.main — ============================================================
2026-03-13 12:00:00 [INFO] agent.main —   Agente de Gestión Académica con MCP y Google AI SDK
2026-03-13 12:00:00 [INFO] agent.main — ============================================================
2026-03-13 12:00:00 [INFO] agent.mcp_client — Connecting to 'filesystem' → npx -y @modelcontextprotocol/server-filesystem ./data
2026-03-13 12:00:01 [INFO] agent.mcp_client — 3 tasks loaded from CSV
2026-03-13 12:00:01 [INFO] agent.agent_logic — Processing: Proyecto Final (Sistemas AI) — Status: Pendiente
2026-03-13 12:00:01 [INFO] agent.mcp_client — Calendar event created: Proyecto Final - Sistemas AI
2026-03-13 12:00:01 [INFO] agent.agent_logic — Processing: Examen Parcial (Bases de Datos) — Status: Entregado
2026-03-13 12:00:01 [INFO] agent.agent_logic — Skipping delivered task: Examen Parcial
2026-03-13 12:00:01 [INFO] agent.agent_logic — Processing: Informe Investigación (Redes Avanzadas) — Status: Pendiente
2026-03-13 12:00:02 [WARNING] agent.agent_logic — Overdue task detected
2026-03-13 12:00:02 [INFO] agent.mcp_client — Email alert sent to user@gmail.com
2026-03-13 12:00:02 [INFO] agent.main — Events created: 1 | Alerts sent: 1 | Skipped: 1
```

Logs are also written to `logs/agent.log`.

---

## Running Tests

```bash
pytest tests/ -v
```

Tests cover:

- CSV parsing and ISO-8601 date handling
- Business logic decisions (calendar / email / skip)
- Anti-duplicate state management
- MCP tool calls with mocked sessions (no real API calls)
- Gemini fallback behavior

---

## CI Pipeline

GitHub Actions runs on every push and PR to `main`:

```yaml
# .github/workflows/ci.yml
- Install Python 3.12
- Install dependencies
- Run pytest
```

---

## License

University laboratory project — academic use.
