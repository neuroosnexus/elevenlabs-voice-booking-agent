import re
from datetime import datetime

from elevenlabs.types import AgentPlatformSettingsRequestModel, ConversationalConfig

from booking_agent.agent_config import agent_request, build_prompt, dynamic_variables


def test_agent_request_matches_sdk_schema(catalog) -> None:
    body = agent_request(catalog, ["tool_1", "tool_2"], voice_id="voice_x")
    config = ConversationalConfig.model_validate(body["conversation_config"])
    assert config.agent.language == "es"
    assert config.agent.prompt.tool_ids == ["tool_1", "tool_2"]
    assert config.agent.prompt.built_in_tools.end_call is not None
    assert config.tts.model_id == "eleven_flash_v2_5" and config.tts.voice_id == "voice_x"
    settings = AgentPlatformSettingsRequestModel.model_validate(body["platform_settings"])
    assert settings.overrides.conversation_config_override.conversation.text_only is True
    assert "outcome" in settings.data_collection


def test_voice_is_optional(catalog) -> None:
    body = agent_request(catalog, [])
    assert "voice_id" not in body["conversation_config"]["tts"]


def test_prompt_variables_have_placeholders_and_runtime_values(catalog) -> None:
    prompt = build_prompt(catalog)
    used = set(re.findall(r"\{\{(\w+)\}\}", prompt))
    body = agent_request(catalog, [])
    placeholders = body["conversation_config"]["agent"]["dynamic_variables"][
        "dynamic_variable_placeholders"
    ]
    runtime = dynamic_variables(datetime(2026, 12, 18))
    assert used == set(placeholders) == set(runtime)
    assert runtime["today_spoken"] == "viernes 18 de diciembre"


def test_prompt_mentions_every_tool_and_business_facts(catalog) -> None:
    prompt = build_prompt(catalog)
    for name in ("list_services", "check_availability", "book_appointment"):
        assert name in prompt
    assert catalog.business_name in prompt
    assert "Cerrado: domingo" in prompt
