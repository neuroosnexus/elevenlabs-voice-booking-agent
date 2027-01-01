"""Business catalog: services, opening hours and policies, loaded from JSON."""

from __future__ import annotations

import json
import unicodedata
from datetime import time
from importlib import resources
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def normalize(text: str) -> str:
    """Lowercase and strip accents so 'Depilación' and 'depilacion' compare equal."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c)).strip()


class Service(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    duration_minutes: int = Field(gt=0, le=480)
    price: float = Field(ge=0)
    aliases: tuple[str, ...] = ()

    def matches(self, query: str) -> bool:
        q = normalize(query)
        candidates = {normalize(self.id), normalize(self.name), *map(normalize, self.aliases)}
        return q in candidates or any(q and q in c for c in candidates)


class Catalog(BaseModel):
    model_config = ConfigDict(frozen=True)

    business_name: str
    assistant_name: str = "Sofía"
    timezone: str = "America/Mexico_City"
    currency: str = "MXN"
    slot_step_minutes: int = Field(default=30, gt=0)
    booking_horizon_days: int = Field(default=30, gt=0)
    min_notice_minutes: int = Field(default=60, ge=0)
    cancellation_notice_hours: int = Field(default=24, ge=0)
    opening_hours: dict[str, tuple[time, time]]
    services: tuple[Service, ...]
    policies: tuple[str, ...] = ()

    @field_validator("timezone")
    @classmethod
    def _valid_timezone(cls, value: str) -> str:
        ZoneInfo(value)  # raises if unknown
        return value

    @field_validator("opening_hours")
    @classmethod
    def _valid_hours(cls, value: dict[str, tuple[time, time]]) -> dict[str, tuple[time, time]]:
        for day, (start, end) in value.items():
            if day not in WEEKDAYS:
                raise ValueError(f"unknown weekday {day!r}; use one of {WEEKDAYS}")
            if start >= end:
                raise ValueError(f"{day}: opening time must be before closing time")
        return value

    @model_validator(mode="after")
    def _unique_service_ids(self) -> Catalog:
        ids = [s.id for s in self.services]
        if len(ids) != len(set(ids)):
            raise ValueError("service ids must be unique")
        if not ids:
            raise ValueError("the catalog needs at least one service")
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def find_service(self, query: str) -> Service | None:
        """Exact id first, then name/alias match. Returns None when ambiguous or unknown."""
        for service in self.services:
            if service.id == query:
                return service
        matches = [s for s in self.services if s.matches(query)]
        if not matches:
            # Callers and LLMs skip words: "depilación de axilas" for "Depilación láser de axilas"
            words = set(normalize(query).split())
            matches = [s for s in self.services if words <= set(normalize(s.name).split())]
        return matches[0] if len(matches) == 1 else None

    def hours_for(self, weekday: int) -> tuple[time, time] | None:
        return self.opening_hours.get(WEEKDAYS[weekday])


def load_catalog(path: str | Path | None = None) -> Catalog:
    """Load a catalog file, or the bundled demo catalog when no path is given."""
    if path is None:
        raw = (
            resources.files("booking_agent")
            .joinpath("data/catalog.example.json")
            .read_text("utf-8")
        )
    else:
        raw = Path(path).read_text(encoding="utf-8")
    return Catalog.model_validate(json.loads(raw))
