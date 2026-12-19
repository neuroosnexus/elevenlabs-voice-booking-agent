"""Appointment storage. The booking logic only depends on the `AppointmentStore` protocol,
so swapping the JSON file for a real database or a calendar API is a one-class change."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, TypeAdapter

Status = Literal["confirmed", "cancelled"]


class Appointment(BaseModel):
    id: str
    service_id: str
    start: datetime
    end: datetime
    customer_name: str
    phone: str
    status: Status = "confirmed"
    created_at: datetime

    def overlaps(self, start: datetime, end: datetime) -> bool:
        return self.status == "confirmed" and self.start < end and start < self.end


class AppointmentStore(Protocol):
    def all(self) -> list[Appointment]: ...
    def get(self, appointment_id: str) -> Appointment | None: ...
    def save(self, appointment: Appointment) -> None: ...


class InMemoryStore:
    """Thread-safe store for tests and the offline simulator."""

    def __init__(self) -> None:
        self._items: dict[str, Appointment] = {}
        self._lock = threading.Lock()

    def all(self) -> list[Appointment]:
        with self._lock:
            return list(self._items.values())

    def get(self, appointment_id: str) -> Appointment | None:
        with self._lock:
            return self._items.get(appointment_id)

    def save(self, appointment: Appointment) -> None:
        with self._lock:
            self._items[appointment.id] = appointment


_LIST = TypeAdapter(list[Appointment])


class JsonFileStore:
    """Keeps appointments in a JSON file. Writes are atomic (temp file + rename) and guarded
    by a lock, because the SDK runs client tools on a thread pool."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def _read(self) -> dict[str, Appointment]:
        if not self.path.exists():
            return {}
        items = _LIST.validate_json(self.path.read_bytes())
        return {a.id: a for a in items}

    def _write(self, items: dict[str, Appointment]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = _LIST.dump_json(list(items.values()), indent=2)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".appointments-")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def all(self) -> list[Appointment]:
        with self._lock:
            return list(self._read().values())

    def get(self, appointment_id: str) -> Appointment | None:
        with self._lock:
            return self._read().get(appointment_id)

    def save(self, appointment: Appointment) -> None:
        with self._lock:
            items = self._read()
            items[appointment.id] = appointment
            self._write(items)

    def dump(self) -> str:
        """Human-readable dump, handy when recording a demo."""
        return json.dumps(
            [a.model_dump(mode="json") for a in self.all()], indent=2, ensure_ascii=False
        )
