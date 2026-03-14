"""
Agent Logic — Business rules for academic task processing.
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from dateutil import parser as dateutil_parser
from zoneinfo import ZoneInfo

import google.generativeai as genai

logger = logging.getLogger(__name__)


# ─── State management (anti-duplicates) ──────────────────────────────

def load_state(state_path: Path) -> dict:
    """Carga el archivo de estado para evitar duplicados."""
    if state_path.exists():
        with open(state_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"processed_tasks": []}


def save_state(state: dict, state_path: Path) -> None:
    """Persiste el estado actual en disco."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


def task_key(row: pd.Series) -> str:
    """Genera una clave única para cada tarea."""
    return f"{row['Tarea']}|{row['Curso']}|{row['Fecha_Entrega']}"


# ─── Date parsing ────────────────────────────────────────────────────

def parse_dates(df: pd.DataFrame, tz: ZoneInfo) -> pd.DataFrame:
    """Convierte la columna Fecha_Entrega a datetime aware."""
    df = df.copy()
    df["Fecha_Entrega"] = df["Fecha_Entrega"].apply(
        lambda x: dateutil_parser.isoparse(x).replace(tzinfo=tz)
    )
    return df


# ─── Task decision logic ─────────────────────────────────────────────

def decide_action(estado: str, fecha: datetime, now: datetime) -> str:
    """Decide qué acción tomar para una tarea.

    Returns:
        "calendar" — crear evento en calendario
        "email"    — enviar correo de alerta
        "skip"     — ignorar (entregada)
    """
    if estado == "Entregado":
        return "skip"
    if estado == "Pendiente":
        if fecha > now:
            return "calendar"
        return "email"
    return "skip"


# ─── Gemini email generation ─────────────────────────────────────────

def generate_alert_email(
    task: str,
    course: str,
    due_date: str,
    api_key: str,
) -> str:
    """Usa Gemini para generar el cuerpo del correo de alerta."""
    if not api_key:
        logger.warning("No Gemini API key — using fallback email body")
        return _fallback_email_body(task, course, due_date)

    genai.configure(api_key=api_key)
    model = genai.GenerativeModel("gemini-2.0-flash")

    prompt = (
        f"Generate a short academic warning email about a missed deadline "
        f"for the task: {task}, course: {course}, deadline: {due_date}. "
        f"The email should be professional, in English, and urge immediate action."
    )

    try:
        response = model.generate_content(prompt)
        return response.text.strip()
    except Exception as exc:
        logger.error("Gemini error: %s", exc)
        return _fallback_email_body(task, course, due_date)


def _fallback_email_body(task: str, course: str, due_date: str) -> str:
    return (
        f"ALERT: The task '{task}' for the course '{course}' "
        f"had a deadline on {due_date} and has not been submitted. "
        "Please take immediate action."
    )


# ─── Main processing loop ────────────────────────────────────────────

async def process_tasks(
    df: pd.DataFrame,
    *,
    now: datetime,
    state_path: Path,
    processed: set[str],
    on_calendar: Any,
    on_email: Any,
) -> dict[str, int]:
    """Procesa el DataFrame de tareas aplicando las reglas de negocio.

    Args:
        df: DataFrame con columnas Tarea, Curso, Fecha_Entrega, Estado.
        now: Momento actual (aware).
        state_path: Ruta del archivo de estado.
        processed: Conjunto de claves ya procesadas.
        on_calendar: Coroutine(title, course, due_date_iso) para crear evento.
        on_email: Coroutine(task, course, due_date_iso, body) para enviar alerta.

    Returns:
        Dict con contadores: events_created, alerts_sent, skipped.
    """
    events_created = 0
    alerts_sent = 0
    skipped = 0

    for _, row in df.iterrows():
        key = task_key(row)
        tarea = row["Tarea"]
        curso = row["Curso"]
        fecha = row["Fecha_Entrega"]
        estado = row["Estado"].strip()

        logger.info("Processing: %s (%s) — Status: %s | Due: %s", tarea, curso, estado, fecha.isoformat())

        action = decide_action(estado, fecha, now)

        if action == "skip":
            logger.info("Skipping delivered task: %s", tarea)
            skipped += 1
            continue

        if key in processed:
            logger.info("Already processed, skipping: %s", tarea)
            skipped += 1
            continue

        if action == "calendar":
            await on_calendar(tarea, curso, fecha.isoformat())
            events_created += 1
        elif action == "email":
            await on_email(tarea, curso, fecha.isoformat())
            alerts_sent += 1

        processed.add(key)

    # Persist state
    state = {"processed_tasks": list(processed)}
    save_state(state, state_path)

    return {
        "events_created": events_created,
        "alerts_sent": alerts_sent,
        "skipped": skipped,
    }
