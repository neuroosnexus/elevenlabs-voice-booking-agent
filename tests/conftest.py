from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from booking_agent.booking import BookingService
from booking_agent.catalog import Catalog, load_catalog
from booking_agent.store import InMemoryStore

TZ = ZoneInfo("America/Mexico_City")
# Friday 18 Dec 2026, noon in Mexico City.
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=TZ)


@pytest.fixture
def catalog() -> Catalog:
    return load_catalog()


@pytest.fixture
def booking(catalog: Catalog) -> BookingService:
    return BookingService(catalog, InMemoryStore(), clock=lambda: NOW)
