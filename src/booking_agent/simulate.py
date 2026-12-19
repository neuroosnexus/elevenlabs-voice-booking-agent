"""Offline replay of a scripted call.

The agent's lines are scripted, but every tool call goes through the real SDK `ClientTools`
dispatcher (the same code path a live session uses), against the real booking logic. This
lets anyone clone the repo and see the integration work without an API key.
"""

from __future__ import annotations

import json
import re
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from elevenlabs.conversational_ai.conversation import ClientTools

from .agent_config import first_message
from .booking import BookingService
from .tools import spoken_date

Printer = Callable[[str], None]
_PLACEHOLDER = re.compile(r"\{\{\s*([\w.]+)\s*\}\}")


@dataclass
class Turn:
    user: str
    agent: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


def scenario_dates(today: date) -> dict[str, str]:
    """Relative dates so the script works on any day: the next Sunday (closed) and the
    Monday after it."""
    sunday = today + timedelta(days=(6 - today.weekday()) % 7 or 7)
    monday = sunday + timedelta(days=1)
    return {
        "sunday": sunday.isoformat(),
        "sunday_spoken": spoken_date(sunday),
        "day": monday.isoformat(),
        "day_spoken": spoken_date(monday),
    }


def load_scenario(path: str | Path) -> list[Turn]:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return [Turn(**turn) for turn in raw["turns"]]


def _flatten(value: Any, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            out.update(_flatten(v, f"{prefix}{k}."))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            out.update(_flatten(v, f"{prefix}{i}."))
    else:
        out[prefix.rstrip(".")] = str(value)
    return out


def _fill(template: Any, context: dict[str, str]) -> Any:
    if isinstance(template, str):
        return _PLACEHOLDER.sub(lambda m: context.get(m.group(1), m.group(0)), template)
    if isinstance(template, dict):
        return {k: _fill(v, context) for k, v in template.items()}
    if isinstance(template, list):
        return [_fill(v, context) for v in template]
    return template


def call_tool(
    client_tools: ClientTools, name: str, params: dict[str, Any], timeout: float = 5
) -> str:
    """Run one tool through the SDK dispatcher and wait for the result it would send back."""
    done = threading.Event()
    response: dict[str, Any] = {}

    def callback(message: dict[str, Any]) -> None:
        response.update(message)
        done.set()

    client_tools.execute_tool(name, {**params, "tool_call_id": uuid.uuid4().hex}, callback)
    if not done.wait(timeout):
        raise TimeoutError(f"tool {name} did not answer in {timeout}s")
    if response.get("is_error"):
        raise RuntimeError(f"tool {name} raised: {response.get('result')}")
    return str(response["result"])


def run(
    booking: BookingService,
    client_tools: ClientTools,
    turns: list[Turn],
    out: Printer = print,
    now: datetime | None = None,
) -> dict[str, str]:
    """Replay the turns and return the final context (useful in tests)."""
    context = scenario_dates((now or booking.now()).date())
    client_tools.start()
    try:
        out(f"Agente: {first_message(booking.catalog)}")
        for turn in turns:
            out(f"Cliente: {_fill(turn.user, context)}")
            for call in turn.tool_calls:
                params = _fill(call.get("params", {}), context)
                result = call_tool(client_tools, call["name"], params)
                out(f"   -> {call['name']}({json.dumps(params, ensure_ascii=False)})")
                out(f"   <- {result}")
                context.update(_flatten(json.loads(result)))
            out(f"Agente: {_fill(turn.agent, context)}")
    finally:
        client_tools.stop()
    return context
