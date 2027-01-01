import json

import pytest
from pydantic import ValidationError

from booking_agent.catalog import Catalog, load_catalog, normalize


def test_bundled_catalog_loads(catalog: Catalog) -> None:
    assert catalog.business_name
    assert catalog.hours_for(6) is None  # Sunday closed
    assert catalog.hours_for(0) is not None


@pytest.mark.parametrize(
    "query", ["axilas", "Axila", "underarms", "Depilación láser de axilas", "Depilación de axilas"]
)
def test_find_service_by_alias_and_accents(catalog: Catalog, query: str) -> None:
    service = catalog.find_service(query)
    assert service is not None and service.id == "axilas"


def test_ambiguous_or_unknown_service_returns_none(catalog: Catalog) -> None:
    assert catalog.find_service("depilación") is None  # matches several services
    assert catalog.find_service("masaje") is None


def test_normalize_strips_accents() -> None:
    assert normalize("  Valoración  ") == "valoracion"


def test_rejects_bad_hours(tmp_path) -> None:
    data = json.loads(load_catalog().model_dump_json())
    data["opening_hours"] = {"mon": ["19:00", "10:00"]}
    path = tmp_path / "c.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_catalog(path)


def test_rejects_duplicate_service_ids() -> None:
    data = json.loads(load_catalog().model_dump_json())
    data["services"].append(data["services"][0])
    with pytest.raises(ValidationError):
        Catalog.model_validate(data)
