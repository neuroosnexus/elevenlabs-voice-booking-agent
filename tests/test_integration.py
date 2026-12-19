"""Exercises the real SDK pieces that work offline: ClientTools dispatch and request models."""

from types import SimpleNamespace

from elevenlabs.conversational_ai.conversation import ClientTools

from booking_agent import simulate
from booking_agent.integration import provision, register_tools
from booking_agent.tools import build_tools

from .conftest import NOW


def test_tools_run_through_the_sdk_dispatcher(booking) -> None:
    client_tools = register_tools(build_tools(booking), ClientTools())
    client_tools.start()
    try:
        result = simulate.call_tool(
            client_tools, "check_availability", {"service": "axilas", "date": "2026-12-21"}
        )
    finally:
        client_tools.stop()
    assert '"disponible": true' in result


def test_scripted_call_books_an_appointment(booking) -> None:
    from importlib import resources

    path = resources.files("booking_agent").joinpath("data/scenarios/agendar.json")
    lines: list[str] = []
    context = simulate.run(
        booking, register_tools(build_tools(booking), ClientTools()),
        simulate.load_scenario(str(path)), out=lines.append, now=NOW,
    )  # fmt: skip
    folio = context["cita.folio"]
    assert booking.store.get(folio) is not None
    assert any(folio in line for line in lines)
    assert not any("{{" in line for line in lines), "every placeholder was filled"


class FakeClient:
    """Records calls instead of hitting the API."""

    def __init__(self) -> None:
        self.tool_requests: list = []
        self.agent_kwargs: dict = {}
        tools = SimpleNamespace(create=self._create_tool)
        agents = SimpleNamespace(create=self._create_agent)
        self.conversational_ai = SimpleNamespace(tools=tools, agents=agents)

    def _create_tool(self, *, request):
        self.tool_requests.append(request)
        return SimpleNamespace(id=f"tool_{len(self.tool_requests)}")

    def _create_agent(self, **kwargs):
        self.agent_kwargs = kwargs
        return SimpleNamespace(agent_id="agent_123")


def test_provision_creates_tools_then_agent(booking) -> None:
    client = FakeClient()
    specs = build_tools(booking)
    agent_id, tool_ids = provision(
        client, booking.catalog, specs, llm="gemini-2.5-flash", voice_id=None
    )
    assert agent_id == "agent_123"
    assert [r.tool_config.name for r in client.tool_requests] == [s.name for s in specs]
    assert client.agent_kwargs["conversation_config"].agent.prompt.tool_ids == tool_ids


def test_scenario_dates_skip_to_next_sunday() -> None:
    dates = simulate.scenario_dates(NOW.date())  # Friday
    assert dates["sunday"] == "2026-12-20" and dates["day"] == "2026-12-21"
    sunday = simulate.scenario_dates(NOW.date().replace(day=20))
    assert sunday["sunday"] == "2026-12-27"
