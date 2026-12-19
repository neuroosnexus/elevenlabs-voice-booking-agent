import json

import pytest
from elevenlabs.types import ToolRequestModel

from booking_agent.booking import BookingService
from booking_agent.tools import ToolSpec, build_tools, spoken_date


@pytest.fixture
def tools(booking: BookingService) -> dict[str, ToolSpec]:
    return {t.name: t for t in build_tools(booking)}


def call(tools: dict[str, ToolSpec], name: str, **params) -> dict:
    return json.loads(tools[name].handler({"tool_call_id": "abc", **params}))


def test_tool_definitions_are_valid_for_the_platform(tools: dict[str, ToolSpec]) -> None:
    for spec in tools.values():
        model = ToolRequestModel.model_validate({"tool_config": spec.platform_config()})
        assert model.tool_config.type == "client"
        props = spec.parameters["properties"]
        assert set(spec.parameters["required"]) <= set(props)
        assert all(p["description"] for p in props.values())


def test_list_services(tools) -> None:
    result = call(tools, "list_services")
    assert result["ok"] and {s["id"] for s in result["servicios"]} >= {"axilas", "valoracion"}


def test_availability_on_closed_day_suggests_alternatives(tools) -> None:
    result = call(tools, "check_availability", service="axilas", date="2026-12-20")
    assert result["ok"] and result["disponible"] is False
    assert result["dias_alternativos"][0]["fecha"] == "2026-12-21"


def test_availability_limits_and_spreads_suggestions(tools) -> None:
    result = call(tools, "check_availability", service="axilas", date="2026-12-21")
    assert len(result["horarios"]) <= 6
    assert result["horarios"][0] == "10:00" and result["horarios"][-1] >= "16:00"


def test_book_then_find_then_cancel(tools) -> None:
    booked = call(
        tools, "book_appointment", service="axilas", date="2026-12-21", time="10:00",
        customer_name="Mariana López", phone="722 123 4567",
    )  # fmt: skip
    folio = booked["cita"]["folio"]
    found = call(tools, "find_appointments", phone="7221234567")
    assert [c["folio"] for c in found["citas"]] == [folio]
    cancelled = call(tools, "cancel_appointment", appointment_id=folio, phone="7221234567")
    assert cancelled["ok"] and cancelled["cancelada"]["folio"] == folio


def test_business_errors_come_back_as_messages(tools) -> None:
    result = call(tools, "check_availability", service="masaje", date="2026-12-21")
    assert result == {"ok": False, "error": result["error"]}
    assert "servicios disponibles" in result["error"]


def test_invalid_arguments_name_the_fields(tools) -> None:
    result = call(tools, "book_appointment", service="axilas", date="mañana", time="10:00")
    assert not result["ok"]
    assert "date" in result["error"] and "phone" in result["error"]


def test_unexpected_errors_are_hidden(tools, booking, monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise RuntimeError("database down")

    monkeypatch.setattr(booking.store, "all", boom)
    result = call(tools, "find_appointments", phone="7221234567")
    assert not result["ok"] and "database" not in result["error"]


def test_spoken_date_is_spanish() -> None:
    from datetime import date

    assert spoken_date(date(2026, 12, 21)) == "lunes 21 de diciembre"
