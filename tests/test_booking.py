import threading
from datetime import date, time, timedelta

import pytest

from booking_agent.booking import BookingError, BookingService, normalize_phone
from booking_agent.store import JsonFileStore

from .conftest import NOW

MONDAY = date(2026, 12, 21)
SUNDAY = date(2026, 12, 20)


def axilas(booking: BookingService):
    return booking.service("axilas")


def test_closed_day_has_no_slots(booking: BookingService) -> None:
    assert booking.available_slots(axilas(booking), SUNDAY) == []


def test_slots_respect_hours_and_duration(booking: BookingService) -> None:
    slots = booking.available_slots(booking.service("piernas"), MONDAY)  # 60 min
    assert slots[0].time() == time(10, 0)
    assert slots[-1].time() == time(18, 0)  # last one must end by 19:00


def test_same_day_respects_min_notice(booking: BookingService) -> None:
    slots = booking.available_slots(axilas(booking), NOW.date())
    assert slots and all(s >= NOW + timedelta(minutes=60) for s in slots)


def test_past_and_far_future_days_are_rejected(booking: BookingService) -> None:
    with pytest.raises(BookingError):
        booking.available_slots(axilas(booking), NOW.date() - timedelta(days=1))
    with pytest.raises(BookingError):
        booking.available_slots(axilas(booking), NOW.date() + timedelta(days=60))


def test_booking_takes_the_slot(booking: BookingService) -> None:
    appt = booking.book("axilas", MONDAY, time(10, 0), "Mariana López", "+52 722 123 4567")
    assert appt.phone == "7221234567"
    assert len(appt.id) == 6
    assert appt.start.time() == time(10, 0)
    assert appt.start not in booking.available_slots(axilas(booking), MONDAY)
    # a 60-minute service starting at 10:00 would overlap it, so it is not offered either
    piernas = [s.time() for s in booking.available_slots(booking.service("piernas"), MONDAY)]
    assert time(10, 0) not in piernas


def test_double_booking_is_refused(booking: BookingService) -> None:
    booking.book("axilas", MONDAY, time(10, 0), "Mariana López", "7221234567")
    with pytest.raises(BookingError, match="ya no está disponible"):
        booking.book("axilas", MONDAY, time(10, 0), "Otra Persona", "5512345678")


def test_retrying_the_same_booking_is_idempotent(booking: BookingService) -> None:
    first = booking.book("axilas", MONDAY, time(10, 0), "Mariana López", "7221234567")
    again = booking.book("axilas", MONDAY, time(10, 0), "Mariana López", "722-123-4567")
    assert again.id == first.id
    assert len(booking.store.all()) == 1


def test_off_grid_time_is_refused(booking: BookingService) -> None:
    with pytest.raises(BookingError):
        booking.book("axilas", MONDAY, time(10, 10), "Mariana López", "7221234567")


@pytest.mark.parametrize(
    "raw", ["7221234567", "722 123 4567", "(722) 123-4567", "+52 722 123 4567", "+521 7221234567"]
)
def test_phone_formats(raw: str) -> None:
    assert normalize_phone(raw) == "7221234567"


@pytest.mark.parametrize("raw", ["12345", "722123456789", ""])
def test_bad_phone(raw: str) -> None:
    with pytest.raises(BookingError):
        normalize_phone(raw)


def test_concurrent_requests_get_one_booking(booking: BookingService) -> None:
    results: list[str] = []

    def attempt(i: int) -> None:
        try:
            booking.book("axilas", MONDAY, time(12, 0), f"Cliente {i}", f"55123456{i:02d}")
            results.append("ok")
        except BookingError:
            results.append("taken")

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count("ok") == 1


def test_cancel_flow(booking: BookingService) -> None:
    appt = booking.book("axilas", MONDAY, time(10, 0), "Mariana López", "7221234567")
    assert [a.id for a in booking.upcoming_for("7221234567")] == [appt.id]
    with pytest.raises(BookingError, match="No encontré"):
        booking.cancel(appt.id, "5500000000")  # wrong phone: same message as not found
    cancelled = booking.cancel(appt.id.lower(), "7221234567")
    assert cancelled.status == "cancelled"
    assert booking.upcoming_for("7221234567") == []
    assert appt.start in booking.available_slots(axilas(booking), MONDAY)


def test_cancel_too_late(booking: BookingService) -> None:
    today_slot = booking.available_slots(axilas(booking), NOW.date())[0]
    appt = booking.book("axilas", today_slot.date(), today_slot.time(), "Ana Ruiz", "7221234567")
    with pytest.raises(BookingError, match="24 horas"):
        booking.cancel(appt.id, "7221234567")


def test_json_store_persists(tmp_path, catalog) -> None:
    path = tmp_path / "data" / "appointments.json"
    first = BookingService(catalog, JsonFileStore(path), clock=lambda: NOW)
    appt = first.book("axilas", MONDAY, time(10, 0), "Mariana López", "7221234567")
    second = BookingService(catalog, JsonFileStore(path), clock=lambda: NOW)
    assert second.store.get(appt.id) == appt
    assert "Mariana" in JsonFileStore(path).dump()
