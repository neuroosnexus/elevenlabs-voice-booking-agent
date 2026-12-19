"""Settings from environment variables (and an optional .env file). Secrets never live in code."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .agent_config import DEFAULT_LLM


def load_dotenv(path: str | Path = ".env") -> None:
    """Minimal .env loader: KEY=VALUE lines, # comments, never overrides real env vars."""
    file = Path(path)
    if not file.is_file():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        if key.strip() and value:
            os.environ.setdefault(key.strip(), value)


class MissingSetting(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    api_key: str | None
    agent_id: str | None
    voice_id: str | None
    catalog_path: str | None
    db_path: str
    llm: str

    @classmethod
    def from_env(cls) -> Settings:
        def get(name: str) -> str | None:
            return os.environ.get(name) or None

        return cls(
            api_key=get("ELEVENLABS_API_KEY"),
            agent_id=get("ELEVENLABS_AGENT_ID"),
            voice_id=get("ELEVENLABS_VOICE_ID"),
            catalog_path=get("BOOKING_CATALOG"),
            db_path=get("BOOKING_DB") or "data/appointments.json",
            llm=get("BOOKING_LLM") or DEFAULT_LLM,
        )

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            env = {"api_key": "ELEVENLABS_API_KEY", "agent_id": "ELEVENLABS_AGENT_ID",
                   "voice_id": "ELEVENLABS_VOICE_ID"}  # fmt: skip
            raise MissingSetting(
                "Missing " + ", ".join(env.get(n, n) for n in missing) + " (see .env.example)."
            )
