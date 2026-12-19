"""Client tools exposed to the voice agent.

Each tool is described once (name, description, JSON schema) and that single definition is
used both to register the handler with the SDK's `ClientTools` and to create the tool on the
ElevenLabs platform, so the two can never drift apart.

Handlers never raise into the SDK: they always return a JSON string with `ok: true|false`.
Expected problems (slot taken, bad phone) come back as a Spanish message the agent can read
aloud; unexpected exceptions are logged and replaced by a generic message.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time
from typing import Any

from pydantic import BaseModel, ValidationError

from .booking import BookingError, BookingService
from .store import Appointment

log = logging.getLogger(__name__)

DAYS_ES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MONTHS_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)  # fmt: skip

Handler = Callable[[dict[str, Any]], str]


def spoken_date(day: date) -> str:
    return f"{DAYS_ES[day.weekday()]} {day.day} de {MONTHS_ES[day.month - 1]}"


def spoken_time(moment: datetime | time) -> str:
    return f"{moment.hour}:{moment.minute:02d}"


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def platform_config(self, response_timeout_secs: int = 10) -> dict[str, Any]:
        """The `tool_config` body for `POST /v1/convai/tools` (type=client)."""
        return {
            "type": "client",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters,
            "expects_response": True,
            "response_timeout_secs": response_timeout_secs,
        }


def _schema(
    properties: dict[str, tuple[str, str]], required: list[str] | None = None
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            name: {"type": kind, "description": desc} for name, (kind, desc) in properties.items()
        },
        "required": list(properties) if required is None else required,
    }


# ----- argument models (validate what the LLM sends) ---------------------
class _Args(BaseModel):
    model_config = {"extra": "ignore"}  # the SDK adds tool_call_id


class AvailabilityArgs(_Args):
    service: str
    date: date


class BookArgs(_Args):
    service: str
    date: date
    time: time
    customer_name: str
    phone: str


class PhoneArgs(_Args):
    phone: str


class CancelArgs(_Args):
    appointment_id: str
    phone: str


def _ok(**data: Any) -> str:
    return json.dumps({"ok": True, **data}, ensure_ascii=False, default=str)


def _error(message: str) -> str:
    return json.dumps({"ok": False, "error": message}, ensure_ascii=False)


def _safe(fn: Callable[[dict[str, Any]], str]) -> Handler:
    def wrapper(params: dict[str, Any]) -> str:
        try:
            return fn(params)
        except BookingError as exc:
            return _error(str(exc))
        except ValidationError as exc:
            fields = ", ".join(str(e["loc"][0]) for e in exc.errors() if e["loc"])
            return _error(f"Faltan datos o no son válidos: {fields}. Pídeselos al cliente.")
        except Exception:
            log.exception("tool %s failed", getattr(fn, "__name__", "?"))
            return _error("Tuve un problema técnico. Ofrece que una persona del equipo le llame.")

    wrapper.__name__ = getattr(fn, "__name__", "tool")
    return wrapper


def _describe(appointment: Appointment, booking: BookingService) -> dict[str, Any]:
    service = booking.service(appointment.service_id)
    start = appointment.start
    return {
        "folio": appointment.id,
        "servicio": service.name,
        "fecha": appointment.start.date().isoformat(),
        "hora": appointment.start.strftime("%H:%M"),
        "para_decir": f"{spoken_date(start.date())} a las {spoken_time(start)}",
        "nombre": appointment.customer_name,
    }


def build_tools(booking: BookingService, max_slots: int = 6) -> list[ToolSpec]:
    """Bind the tool handlers to one BookingService instance."""
    currency = booking.catalog.currency

    def list_services(_: dict[str, Any]) -> str:
        return _ok(
            servicios=[
                {
                    "id": s.id,
                    "nombre": s.name,
                    "duracion_minutos": s.duration_minutes,
                    "precio": f"{s.price:,.0f} {currency}" if s.price else "sin costo",
                }
                for s in booking.catalog.services
            ],
            politicas=list(booking.catalog.policies),
        )

    def check_availability(params: dict[str, Any]) -> str:
        args = AvailabilityArgs.model_validate(params)
        service = booking.service(args.service)
        slots = booking.available_slots(service, args.date)
        if not slots:
            alternatives = booking.next_open_days(service, args.date)
            return _ok(
                disponible=False,
                mensaje=f"No hay lugares el {spoken_date(args.date)}.",
                dias_alternativos=[
                    {"fecha": d.isoformat(), "para_decir": spoken_date(d)} for d in alternatives
                ],
            )
        # Spread the suggestions across the day instead of listing the first N.
        stride = max(1, len(slots) // max_slots)
        picked = slots[::stride][:max_slots]
        return _ok(
            disponible=True,
            servicio=service.name,
            fecha=args.date.isoformat(),
            para_decir=spoken_date(args.date),
            horarios=[s.strftime("%H:%M") for s in picked],
            total_horarios_libres=len(slots),
        )

    def book_appointment(params: dict[str, Any]) -> str:
        args = BookArgs.model_validate(params)
        appointment = booking.book(
            args.service, args.date, args.time, args.customer_name, args.phone
        )
        return _ok(cita=_describe(appointment, booking))

    def find_appointments(params: dict[str, Any]) -> str:
        args = PhoneArgs.model_validate(params)
        items = booking.upcoming_for(args.phone)
        return _ok(citas=[_describe(a, booking) for a in items])

    def cancel_appointment(params: dict[str, Any]) -> str:
        args = CancelArgs.model_validate(params)
        cancelled = booking.cancel(args.appointment_id, args.phone)
        return _ok(cancelada=_describe(cancelled, booking))

    date_desc = "Fecha en formato YYYY-MM-DD, calculada a partir de la fecha de hoy."
    phone_desc = "Teléfono del cliente a 10 dígitos, solo números."
    service_desc = "Id o nombre del servicio, tal como aparece en list_services."

    return [
        ToolSpec(
            "list_services",
            "Lista los servicios con precio y duración, y las políticas del negocio. "
            "Úsala cuando el cliente pregunte qué servicios hay o cuánto cuestan.",
            _schema({}),
            _safe(list_services),
        ),
        ToolSpec(
            "check_availability",
            "Consulta los horarios libres de un servicio en una fecha. Úsala siempre antes de "
            "ofrecer o confirmar un horario; nunca inventes horarios.",
            _schema({"service": ("string", service_desc), "date": ("string", date_desc)}),
            _safe(check_availability),
        ),
        ToolSpec(
            "book_appointment",
            "Agenda la cita. Úsala solo después de repetirle al cliente servicio, fecha, hora, "
            "nombre y teléfono, y de que él lo confirme.",
            _schema(
                {
                    "service": ("string", service_desc),
                    "date": ("string", date_desc),
                    "time": ("string", "Hora de inicio en formato 24 h HH:MM, por ejemplo 16:30."),
                    "customer_name": ("string", "Nombre completo del cliente."),
                    "phone": ("string", phone_desc),
                }
            ),
            _safe(book_appointment),
        ),
        ToolSpec(
            "find_appointments",
            "Busca las próximas citas confirmadas de un cliente por su teléfono.",
            _schema({"phone": ("string", phone_desc)}),
            _safe(find_appointments),
        ),
        ToolSpec(
            "cancel_appointment",
            "Cancela una cita. Pide el folio y el teléfono, y confirma con el cliente antes.",
            _schema(
                {
                    "appointment_id": ("string", "Folio de 6 caracteres de la cita."),
                    "phone": ("string", phone_desc),
                }
            ),
            _safe(cancel_appointment),
        ),
    ]
