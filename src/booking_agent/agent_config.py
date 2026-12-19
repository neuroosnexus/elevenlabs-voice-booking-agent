"""Agent definition as code: system prompt, first message and the request bodies sent to the
ElevenLabs API. Keeping this in version control (instead of only in the dashboard) means every
prompt change is reviewed, diffed and reproducible across environments."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .catalog import Catalog
from .tools import spoken_date

# Flash v2.5 is ElevenLabs' low-latency multilingual model; the English-only Flash v2
# cannot be used for a Spanish agent.
DEFAULT_TTS_MODEL = "eleven_flash_v2_5"
DEFAULT_LLM = "gemini-2.5-flash"

PROMPT_TEMPLATE = """\
# Personalidad
Eres {assistant}, recepcionista de {business}. Eres cálida, clara y eficiente. Hablas español \
de México y tratas al cliente de "usted" hasta que te pida lo contrario.

# Entorno
Atiendes llamadas de voz. El cliente no ve una pantalla: todo lo que digas se escucha.
Hoy es {{{{today_spoken}}}} ({{{{today_iso}}}}), zona horaria {timezone}.

# Tono
- Respuestas cortas: una o dos frases por turno.
- Di las fechas como "martes 22 de diciembre" y las horas como "cuatro y media de la tarde".
- Ofrece como máximo tres horarios a la vez.
- Lee los números de teléfono y los folios por partes, despacio.

# Objetivo
Ayudar al cliente a agendar, consultar o cancelar una cita:
1. Entiende qué servicio quiere. Si duda, usa list_services y explícale las opciones.
2. Pregunta qué día prefiere y consulta check_availability. Nunca inventes horarios.
3. Cuando elija horario, pide nombre completo y teléfono a 10 dígitos.
4. Repite servicio, fecha, hora, nombre y teléfono, y espera un "sí" claro.
5. Llama a book_appointment y dale el folio de la cita.
6. Pregunta si necesita algo más y despídete.

# Herramientas
- Calcula las fechas relativas ("mañana", "el viernes") a partir de la fecha de hoy y envíalas \
como YYYY-MM-DD.
- Si una herramienta responde ok=false, explica el mensaje con tus palabras y ofrece una \
alternativa. No repitas la misma llamada sin cambiar algo.
- Si una herramienta falla por un problema técnico, discúlpate y ofrece que alguien del equipo \
le llame.

# Límites
- No des consejos médicos ni prometas resultados. Para dudas de salud, ofrece la valoración \
gratuita.
- No compartas datos de otras citas o de otros clientes.
- Si el cliente quiere hablar con una persona o se molesta, dile que alguien del equipo le \
devolverá la llamada y termina la llamada con amabilidad.
- Si te preguntan, di con naturalidad que eres una asistente virtual.

# Información del negocio
Horario: {hours}
Políticas:
{policies}
"""

DAY_NAMES = {"mon": "lunes", "tue": "martes", "wed": "miércoles", "thu": "jueves",
             "fri": "viernes", "sat": "sábado", "sun": "domingo"}  # fmt: skip


def _hours_text(catalog: Catalog) -> str:
    parts = [
        f"{DAY_NAMES[day]} de {start:%H:%M} a {end:%H:%M}"
        for day, (start, end) in catalog.opening_hours.items()
    ]
    closed = [DAY_NAMES[d] for d in DAY_NAMES if d not in catalog.opening_hours]
    text = "; ".join(parts)
    return f"{text}. Cerrado: {', '.join(closed)}." if closed else f"{text}."


def build_prompt(catalog: Catalog) -> str:
    policies = "\n".join(f"- {p}" for p in catalog.policies) or "- (sin políticas registradas)"
    return PROMPT_TEMPLATE.format(
        assistant=catalog.assistant_name,
        business=catalog.business_name,
        timezone=catalog.timezone,
        hours=_hours_text(catalog),
        policies=policies,
    )


def first_message(catalog: Catalog) -> str:
    return (
        f"¡Hola! Gracias por llamar a {catalog.business_name}, le atiende "
        f"{catalog.assistant_name}. ¿En qué le puedo ayudar?"
    )


def dynamic_variables(now: datetime) -> dict[str, str]:
    """Values injected at the start of each conversation (see `ConversationInitiationData`)."""
    return {"today_iso": now.date().isoformat(), "today_spoken": spoken_date(now.date())}


def agent_request(
    catalog: Catalog,
    tool_ids: list[str],
    *,
    llm: str = DEFAULT_LLM,
    voice_id: str | None = None,
    tts_model: str = DEFAULT_TTS_MODEL,
) -> dict[str, Any]:
    """Body for `client.conversational_ai.agents.create(...)`."""
    tts: dict[str, Any] = {"model_id": tts_model}
    if voice_id:
        tts["voice_id"] = voice_id
    placeholders = dynamic_variables(datetime(2026, 1, 5))
    return {
        "name": f"{catalog.business_name} - recepción por voz",
        "tags": ["portfolio", "appointments", "es-MX"],
        "conversation_config": {
            "agent": {
                "language": "es",
                "first_message": first_message(catalog),
                "dynamic_variables": {"dynamic_variable_placeholders": placeholders},
                "prompt": {
                    "prompt": build_prompt(catalog),
                    "llm": llm,
                    "temperature": 0.3,
                    "timezone": catalog.timezone,
                    "tool_ids": tool_ids,
                    "built_in_tools": {
                        "end_call": {
                            "type": "system",
                            "name": "end_call",
                            "description": "Termina la llamada cuando el cliente se despide o "
                            "pide que alguien del equipo le llame.",
                            "params": {"system_tool_type": "end_call"},
                        }
                    },
                },
            },
            "tts": tts,
        },
        "platform_settings": {
            # Lets `booking-agent chat` open a text-only session against the same agent.
            "overrides": {"conversation_config_override": {"conversation": {"text_only": True}}},
            # Structured fields ElevenLabs extracts after every call, visible in the dashboard
            # and in post-call webhooks.
            "data_collection": {
                "outcome": {
                    "type": "string",
                    "description": "Resultado de la llamada.",
                    "enum": ["booked", "cancelled", "info_only", "handoff", "no_resolution"],
                },
                "service_id": {
                    "type": "string",
                    "description": "Id del servicio que pidió el cliente, si lo hubo.",
                },
            },
            "evaluation": {
                "criteria": [
                    {
                        "id": "confirmed_before_booking",
                        "name": "Confirmó antes de agendar",
                        "type": "prompt",
                        "conversation_goal_prompt": (
                            "La agente repitió servicio, fecha, hora, nombre y teléfono, y el "
                            "cliente dijo que sí, antes de agendar la cita."
                        ),
                    }
                ]
            },
        },
    }
