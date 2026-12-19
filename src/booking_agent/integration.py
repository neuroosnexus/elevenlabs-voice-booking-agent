"""The only module that talks to ElevenLabs. Everything else is plain Python."""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from elevenlabs.conversational_ai.conversation import (
    ClientTools,
    Conversation,
    ConversationInitiationData,
)
from elevenlabs.types import ConversationalConfig, ToolRequestModel

from .agent_config import agent_request
from .catalog import Catalog
from .tools import ToolSpec

if TYPE_CHECKING:
    from elevenlabs.client import ElevenLabs

log = logging.getLogger(__name__)


def make_client(api_key: str) -> ElevenLabs:
    from elevenlabs.client import ElevenLabs

    return ElevenLabs(api_key=api_key)


def register_tools(
    specs: Iterable[ToolSpec], client_tools: ClientTools | None = None
) -> ClientTools:
    """Register every handler under the same name the platform knows the tool by."""
    client_tools = client_tools or ClientTools()
    for spec in specs:
        client_tools.register(spec.name, spec.handler, is_async=False)
    return client_tools


def provision(
    client: ElevenLabs,
    catalog: Catalog,
    specs: list[ToolSpec],
    *,
    llm: str,
    voice_id: str | None,
) -> tuple[str, list[str]]:
    """Create the client tools in the workspace, then an agent that uses them.

    Returns (agent_id, tool_ids). Tools are created first because agents reference them by id
    (the inline `tools` field on the prompt is deprecated).
    """
    tool_ids: list[str] = []
    for spec in specs:
        request = ToolRequestModel.model_validate({"tool_config": spec.platform_config()})
        created = client.conversational_ai.tools.create(request=request)
        log.info("created tool %s -> %s", spec.name, created.id)
        tool_ids.append(created.id)

    body = agent_request(catalog, tool_ids, llm=llm, voice_id=voice_id)
    agent = client.conversational_ai.agents.create(
        name=body["name"],
        tags=body["tags"],
        conversation_config=ConversationalConfig.model_validate(body["conversation_config"]),
        platform_settings=body["platform_settings"],
    )
    return agent.agent_id, tool_ids


def start_conversation(
    client: ElevenLabs,
    agent_id: str,
    client_tools: ClientTools,
    variables: dict[str, str],
    *,
    voice: bool,
    on_agent: Callable[[str], None],
    on_user: Callable[[str], None],
) -> Conversation:
    """Open a session. Voice mode uses the default microphone and speakers (needs the
    `voice` extra); text mode sends typed messages over the same WebSocket."""
    audio: Any = None
    if voice:
        from elevenlabs.conversational_ai.default_audio_interface import DefaultAudioInterface

        audio = DefaultAudioInterface()

    conversation = Conversation(
        client,
        agent_id,
        requires_auth=True,
        audio_interface=audio,
        config=ConversationInitiationData(dynamic_variables=variables),
        client_tools=client_tools,
        callback_agent_response=on_agent,
        callback_user_transcript=on_user,
        callback_unhandled_client_tool_call=lambda call: log.warning(
            "unhandled tool call: %s", call
        ),
    )
    conversation.start_session()
    return conversation


def synthesize(client: ElevenLabs, voice_id: str, text: str, model_id: str) -> bytes:
    """Text-to-speech, e.g. to pre-render the greeting or hold messages."""
    chunks = client.text_to_speech.convert(
        voice_id, text=text, model_id=model_id, output_format="mp3_44100_128"
    )
    return b"".join(chunks)
