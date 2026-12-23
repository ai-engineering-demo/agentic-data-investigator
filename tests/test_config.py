import pytest

from investigator.config import ConfigError, load_settings

KEY = "sk-test-0123456789abcdef"


def make_env(**overrides: str) -> dict[str, str]:
    env = {
        "LEHMUS_API_KEY": KEY,
        "LEHMUS_BASE_URL": "https://example.invalid/v1",
        "LEHMUS_MODEL": "model-a",
        "MCP_URL": "http://127.0.0.1:8000/mcp",
        "MAX_ROUNDS": "4",
        "MAX_LLM_CALLS": "25",
        "MAX_TOOL_CALLS": "20",
        "CRITIC_MAX_QUERIES": "3",
        "ANALYST_MAX_TOOL_CALLS": "10",
        "RUN_TIMEOUT_S": "600",
        "MAX_ROWS_TO_MODEL": "50",
        "LLM_TIMEOUT_S": "120",
        "SEED_DIR": "seed",
    }
    env.update(overrides)
    return env


@pytest.mark.parametrize("name", ["LEHMUS_API_KEY", "MCP_URL", "MAX_LLM_CALLS"])
def test_missing_variable_is_named(name: str) -> None:
    env = make_env()
    del env[name]
    with pytest.raises(ConfigError, match=f"Missing required environment variable: {name}"):
        load_settings(env)


def test_invalid_value_is_not_echoed() -> None:
    with pytest.raises(ConfigError) as error:
        load_settings(make_env(MAX_ROUNDS=KEY))
    assert "MAX_ROUNDS" in str(error.value)
    assert KEY not in str(error.value)


def test_repr_and_str_mask_the_key() -> None:
    settings = load_settings(make_env())
    for text in (repr(settings), str(settings)):
        assert KEY not in text
        assert "lehmus_api_key='***'" in text


def test_recovery_settings_are_optional_and_validated() -> None:
    settings = load_settings(make_env())
    assert (settings.llm_retries, settings.llm_recovery_max_s) == (4, 900.0)
    settings = load_settings(make_env(LLM_RETRIES="0", LLM_RECOVERY_MAX_S="60"))
    assert (settings.llm_retries, settings.llm_recovery_max_s) == (0, 60.0)
    with pytest.raises(ConfigError, match="LLM_RETRIES"):
        load_settings(make_env(LLM_RETRIES="-1"))
    with pytest.raises(ConfigError, match="LLM_RECOVERY_MAX_S"):
        load_settings(make_env(LLM_RECOVERY_MAX_S="0"))
