"""Command line entry point: `booking-agent <command>`."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from importlib import resources
from pathlib import Path

from .agent_config import DEFAULT_TTS_MODEL, build_prompt, dynamic_variables
from .booking import BookingService
from .catalog import load_catalog
from .config import MissingSetting, Settings, load_dotenv
from .store import InMemoryStore, JsonFileStore
from .tools import build_tools


def _booking(settings: Settings, *, in_memory: bool = False) -> BookingService:
    catalog = load_catalog(settings.catalog_path)
    store = InMemoryStore() if in_memory else JsonFileStore(settings.db_path)
    return BookingService(catalog, store)


def cmd_simulate(settings: Settings, args: argparse.Namespace) -> int:
    from elevenlabs.conversational_ai.conversation import ClientTools

    from . import simulate
    from .integration import register_tools

    booking = _booking(settings, in_memory=True)
    path = args.scenario or resources.files("booking_agent").joinpath("data/scenarios/agendar.json")
    turns = simulate.load_scenario(str(path))
    simulate.run(booking, register_tools(build_tools(booking), ClientTools()), turns)
    return 0


def cmd_prompt(settings: Settings, args: argparse.Namespace) -> int:
    print(build_prompt(load_catalog(settings.catalog_path)))
    return 0


def cmd_provision(settings: Settings, args: argparse.Namespace) -> int:
    from .integration import make_client, provision

    settings.require("api_key")
    assert settings.api_key
    booking = _booking(settings)
    agent_id, tool_ids = provision(
        make_client(settings.api_key),
        booking.catalog,
        build_tools(booking),
        llm=settings.llm,
        voice_id=settings.voice_id,
    )
    print(f"Created {len(tool_ids)} client tools and the agent.")
    print(f"Add this line to your .env:\nELEVENLABS_AGENT_ID={agent_id}")
    return 0


def cmd_converse(settings: Settings, args: argparse.Namespace) -> int:
    from .integration import make_client, register_tools, start_conversation

    settings.require("api_key", "agent_id")
    assert settings.api_key and settings.agent_id
    booking = _booking(settings)
    voice = args.command == "voice"
    conversation = start_conversation(
        make_client(settings.api_key),
        settings.agent_id,
        register_tools(build_tools(booking)),
        dynamic_variables(booking.now()),
        voice=voice,
        on_agent=lambda text: print(f"Agente: {text}"),
        on_user=lambda text: print(f"Cliente: {text}") if voice else None,
    )
    signal.signal(signal.SIGINT, lambda *_: conversation.end_session())
    if voice:
        print("Habla al micrófono. Ctrl+C para terminar.")
    else:
        print("Escribe tus mensajes. Línea vacía o Ctrl+C para terminar.")
        try:
            for line in sys.stdin:
                if not line.strip():
                    break
                conversation.send_user_message(line.strip())
        except KeyboardInterrupt:
            pass
        conversation.end_session()
    conversation_id = conversation.wait_for_session_end()
    print(f"\nConversation ID: {conversation_id}")
    print(f"Citas guardadas en {settings.db_path}")
    return 0


def cmd_say(settings: Settings, args: argparse.Namespace) -> int:
    from .integration import make_client, synthesize

    settings.require("api_key", "voice_id")
    assert settings.api_key and settings.voice_id
    audio = synthesize(
        make_client(settings.api_key), settings.voice_id, args.text, DEFAULT_TTS_MODEL
    )
    Path(args.output).write_bytes(audio)
    print(f"Saved {len(audio):,} bytes to {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="booking-agent", description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("simulate", help="replay a scripted call offline (no API key needed)")
    p.add_argument("--scenario", help="path to a scenario JSON file")
    p.set_defaults(func=cmd_simulate)

    sub.add_parser("prompt", help="print the system prompt").set_defaults(func=cmd_prompt)
    sub.add_parser(
        "provision", help="create the tools and agent in your ElevenLabs account"
    ).set_defaults(func=cmd_provision)
    sub.add_parser("voice", help="talk to the agent with your microphone").set_defaults(
        func=cmd_converse
    )
    sub.add_parser("chat", help="type to the agent (text-only session)").set_defaults(
        func=cmd_converse
    )

    p = sub.add_parser("say", help="render text to speech with your voice ID")
    p.add_argument("text")
    p.add_argument("-o", "--output", default="greeting.mp3")
    p.set_defaults(func=cmd_say)
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    try:
        return int(args.func(Settings.from_env(), args))
    except MissingSetting as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
