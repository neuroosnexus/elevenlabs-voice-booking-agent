"""Booking rules. Everything here is plain Python with an injectable clock, so it is fully
testable without a network connection or an ElevenLabs account."""

from __future__ import annotations

import re
import secrets
import threading
from collections.abc import Callable
from datetime import date, datetime, time, timedelta

from .catalog import Catalog, Service
from .store import Appointment, AppointmentStore

Clock = Callable[[], datetime]


class BookingError(Exception):
    """A problem the caller can fix. The message is written in Spanish because the agent
    reads it back to the customer."""


def normalize_phone(raw: str) -> str:
    """Accept common Mexican formats (+52, spaces, dashes) and return the 10-digit number."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 12 and digits.startswith("52"):
        digits = digits[2:]
    elif len(digits) == 13 and digits.startswith("521"):
        digits = digits[3:]
    if len(digits) != 10:
        raise BookingError("El teléfono debe tener 10 dígitos. ¿Me lo puede repetir?")
    return digits


class BookingService:
    def __init__(self, catalog: Catalog, store: AppointmentStore, clock: Clock | None = None):
        self.catalog = catalog
        self.store = store
        self._clock = clock or (lambda: datetime.now(tz=catalog.tz))
        # Check-then-write must be atomic: two callers must never get the same slot.
        self._lock = threading.Lock()

    # ----- time helpers -------------------------------------------------
    def now(self) -> datetime:
        return self._clock().astimezone(self.catalog.tz)

    def _local(self, day: date, at: time) -> datetime:
        return datetime.combine(day, at, tzinfo=self.catalog.tz)

    def service(self, query: str) -> Service:
        service = self.catalog.find_service(query)
        if service is None:
            names = ", ".join(s.name for s in self.catalog.services)
            raise BookingError(f"No encontré ese servicio. Los servicios disponibles son: {names}.")
        return service

    # ----- availability -------------------------------------------------
    def _validate_day(self, day: date) -> None:
        today = self.now().date()
        if day < today:
            raise BookingError("Esa fecha ya pasó. ¿Qué otro día le acomoda?")
        if day > today + timedelta(days=self.catalog.booking_horizon_days):
            days = self.catalog.booking_horizon_days
            raise BookingError(f"Solo agendamos con hasta {days} días de anticipación.")

    def available_slots(self, service: Service, day: date) -> list[datetime]:
        self._validate_day(day)
        hours = self.catalog.hours_for(day.weekday())
        if hours is None:
            return []
        opens, closes = (self._local(day, t) for t in hours)
        duration = timedelta(minutes=service.duration_minutes)
        step = timedelta(minutes=self.catalog.slot_step_minutes)
        earliest = self.now() + timedelta(minutes=self.catalog.min_notice_minutes)
        booked = self.store.all()

        slots: list[datetime] = []
        start = opens
        while start + duration <= closes:
            end = start + duration
            if start >= earliest and not any(a.overlaps(start, end) for a in booked):
                slots.append(start)
            start += step
        return slots

    def next_open_days(self, service: Service, after: date, limit: int = 3) -> list[date]:
        """Suggest alternatives when the requested day is full or closed."""
        found: list[date] = []
        day = after
        last = self.now().date() + timedelta(days=self.catalog.booking_horizon_days)
        while len(found) < limit and day < last:
            day += timedelta(days=1)
            if self.available_slots(service, day):
                found.append(day)
        return found

    # ----- booking ------------------------------------------------------
    def book(
        self, service_query: str, day: date, at: time, customer_name: str, phone: str
    ) -> Appointment:
        service = self.service(service_query)
        phone = normalize_phone(phone)
        name = " ".join(customer_name.split())
        if len(name) < 2:
            raise BookingError("¿Me puede decir el nombre para la cita?")
        start = self._local(day, at)

        with self._lock:
            existing = self._find_duplicate(service.id, start, phone)
            if existing is not None:
                return existing  # idempotent: the LLM may retry the same tool call
            if start not in self.available_slots(service, day):
                raise BookingError("Ese horario ya no está disponible. Le propongo otro horario.")
            appointment = Appointment(
                id=self._new_id(),
                service_id=service.id,
                start=start,
                end=start + timedelta(minutes=service.duration_minutes),
                customer_name=name,
                phone=phone,
                created_at=self.now(),
            )
            self.store.save(appointment)
            return appointment

    def _find_duplicate(self, service_id: str, start: datetime, phone: str) -> Appointment | None:
        for a in self.store.all():
            if (
                a.status == "confirmed"
                and a.service_id == service_id
                and a.start == start
                and a.phone == phone
            ):
                return a
        return None

    def _new_id(self) -> str:
        # Short, unambiguous and easy to read aloud: no 0/O or 1/I.
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        while True:
            candidate = "".join(secrets.choice(alphabet) for _ in range(6))
            if self.store.get(candidate) is None:
                return candidate

    def upcoming_for(self, phone: str) -> list[Appointment]:
        phone = normalize_phone(phone)
        now = self.now()
        items = [
            a
            for a in self.store.all()
            if a.phone == phone and a.status == "confirmed" and a.start > now
        ]
        return sorted(items, key=lambda a: a.start)

    def cancel(self, appointment_id: str, phone: str) -> Appointment:
        phone = normalize_phone(phone)
        with self._lock:
            appointment = self.store.get(appointment_id.strip().upper())
            # Same message for "not found" and "wrong phone": don't leak other customers' data.
            if (
                appointment is None
                or appointment.phone != phone
                or appointment.status != "confirmed"
            ):
                raise BookingError("No encontré una cita activa con ese folio y teléfono.")
            notice = timedelta(hours=self.catalog.cancellation_notice_hours)
            if appointment.start - self.now() < notice:
                raise BookingError(
                    f"Las cancelaciones se hacen con {self.catalog.cancellation_notice_hours} "
                    "horas de anticipación. Le paso con una persona del equipo para ayudarle."
                )
            cancelled = appointment.model_copy(update={"status": "cancelled"})
            self.store.save(cancelled)
            return cancelled
