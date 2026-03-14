# GEMINI.md — Reglas del Agente de Gestión Académica

## 1. Rol del Agente

Este agente autónomo actúa como asistente de gestión académica. Su propósito es procesar tareas académicas desde un dataset CSV y ejecutar acciones automatizadas conectándose a **servidores MCP reales** (Filesystem, Google Calendar, Gmail) con apoyo de Google Gemini para generación de contenido.

## 2. Flujo de Procesamiento

1. **Lectura**: El agente lee las tareas académicas desde `data/tareas.csv` mediante el MCP Filesystem.
2. **Análisis temporal**: Cada tarea se evalúa comparando su `Fecha_Entrega` (ISO-8601) contra la hora actual en la zona horaria configurada.
3. **Decisión**:
   - Si `Estado = "Pendiente"` y `Fecha_Entrega > ahora` → crear evento en Google Calendar con recordatorio.
   - Si `Estado = "Pendiente"` y `Fecha_Entrega < ahora` → enviar correo de alerta crítica vía Gmail.
   - Si `Estado = "Entregado"` → ignorar la tarea.
4. **Registro**: Toda acción ejecutada se persiste en `logs/agent_state.json`.
5. **Resumen**: Al finalizar, el agente imprime un resumen con totales de eventos creados, alertas enviadas y tareas omitidas.

## 3. Reglas de Negocio

| Condición | Acción |
|---|---|
| Pendiente + fecha futura | Crear evento en calendario con recordatorio 60 min |
| Pendiente + fecha vencida | Generar correo vía Gemini y enviar alerta por Gmail |
| Entregado | No hacer nada |
| Ya procesada | No hacer nada (anti-duplicados) |

## 4. Condiciones de Alerta

- Se envía una alerta **únicamente** cuando una tarea tiene `Estado = "Pendiente"` y su `Fecha_Entrega` ya pasó respecto a `datetime.now()` en la zona horaria configurada.
- El cuerpo del correo es generado por **Google Gemini** usando el modelo `gemini-2.0-flash`.
- Si Gemini no está disponible (API key ausente o error), se usa un texto de alerta predeterminado como fallback.

## 5. Política de No Duplicados

- Cada tarea se identifica de forma única mediante la combinación: `Tarea|Curso|Fecha_Entrega`.
- Antes de procesar, el agente verifica si la clave ya existe en `logs/agent_state.json`.
- Si ya fue procesada, la tarea se omite.
- Las nuevas tareas procesadas se agregan al estado y se persisten al finalizar.

## 6. Manejo de Errores

- **CSV no encontrado**: El agente termina con un mensaje de error claro.
- **Gemini no disponible**: Se utiliza un texto de fallback para el correo de alerta.
- **Fechas inválidas**: Se utiliza `python-dateutil` para parseo robusto de ISO-8601.
- **Estado corrupto**: Si el JSON de estado no existe o es inválido, se inicializa un estado vacío.
- **Servidor MCP no disponible**: Si la conexión a un servidor MCP falla, el error se propaga con un mensaje descriptivo.
- **Configuración MCP ausente**: Si `mcp_servers.json` no existe, el agente termina con error.

## 7. Zona Horaria

- La zona horaria por defecto es **America/Guatemala** (UTC-6).
- Se configura mediante la variable de entorno `TIMEZONE` en el archivo `.env`.
- Todas las comparaciones temporales se realizan con `datetime` aware usando `zoneinfo.ZoneInfo`.
