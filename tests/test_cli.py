import pytest

from booking_agent import cli


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for name in ("ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID", "ELEVENLABS_VOICE_ID"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)  # no stray .env


def test_prompt_command(capsys) -> None:
    assert cli.main(["prompt"]) == 0
    assert "# Objetivo" in capsys.readouterr().out


def test_simulate_command(capsys) -> None:
    assert cli.main(["simulate"]) == 0
    assert "Su folio es" in capsys.readouterr().out


def test_live_commands_need_a_key(capsys) -> None:
    assert cli.main(["provision"]) == 2
    assert "ELEVENLABS_API_KEY" in capsys.readouterr().err


def test_dotenv_does_not_override_real_env(tmp_path, monkeypatch) -> None:
    from booking_agent.config import Settings, load_dotenv

    (tmp_path / ".env").write_text("ELEVENLABS_AGENT_ID=from_file\nELEVENLABS_VOICE_ID=v1\n")
    monkeypatch.setenv("ELEVENLABS_AGENT_ID", "from_shell")
    load_dotenv(tmp_path / ".env")
    settings = Settings.from_env()
    assert settings.agent_id == "from_shell" and settings.voice_id == "v1"
