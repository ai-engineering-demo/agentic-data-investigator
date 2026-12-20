"""Load and validate settings from `.env` and the process environment (SPEC §2).

This is the only module that reads secrets. Process environment variables win over
`.env`, so a single command can override a budget (for example `MAX_LLM_CALLS=3`).
Error messages name the variable but never echo its value.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"


class ConfigError(ValueError):
    """Raised when a required setting is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    lehmus_api_key: str
    lehmus_base_url: str
    lehmus_model: str
    lead_model: str
    analyst_model: str
    critic_model: str
    mcp_url: str
    max_rounds: int
    max_llm_calls: int
    max_tool_calls: int
    critic_max_queries: int
    analyst_max_tool_calls: int
    run_timeout_s: float
    max_rows_to_model: int
    llm_timeout_s: float
    seed_dir: str
    llm_retries: int = 1  # resends of one model request after a transient error: one retry (SPEC §3.6, R-13)
    llm_recovery_max_s: float = 300.0  # most time per run lost to failed model requests and recovery
    portfolio: bool = False

    def __repr__(self) -> str:
        fields = {name: getattr(self, name) for name in self.__dataclass_fields__}
        fields["lehmus_api_key"] = "***"
        body = ", ".join(f"{name}={value!r}" for name, value in fields.items())
        return f"Settings({body})"

    __str__ = __repr__


def _require(env: Mapping[str, str | None], name: str) -> str:
    value = env.get(name)
    if value is None or not value.strip():
        raise ConfigError(f"Missing required environment variable: {name} (set it in .env; see .env.example)")
    value = value.strip()
    if value.startswith("<") and value.endswith(">"):
        raise ConfigError(f"Invalid value for {name}: still the placeholder from .env.example")
    return value


def _model_override(env: Mapping[str, str | None], name: str, default: str) -> str:
    """Optional per-agent model id; unset or empty falls back to LEHMUS_MODEL."""
    raw = env.get(name)
    return _require(env, name) if raw is not None and raw.strip() else default


def _positive_int(env: Mapping[str, str | None], name: str) -> int:
    raw = _require(env, name)
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"Invalid value for {name}: expected a positive integer") from None
    if value < 1:
        raise ConfigError(f"Invalid value for {name}: expected a positive integer")
    return value


def _positive_float(env: Mapping[str, str | None], name: str) -> float:
    raw = _require(env, name)
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(f"Invalid value for {name}: expected a positive number") from None
    if not value > 0:
        raise ConfigError(f"Invalid value for {name}: expected a positive number")
    return value


def _optional(env: Mapping[str, str | None], name: str) -> bool:
    """True when an optional setting is unset or empty, so its default applies."""
    raw = env.get(name)
    return raw is None or not raw.strip()


def _non_negative_int(env: Mapping[str, str | None], name: str) -> int:
    raw = _require(env, name)
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"Invalid value for {name}: expected an integer of 0 or more") from None
    if value < 0:
        raise ConfigError(f"Invalid value for {name}: expected an integer of 0 or more")
    return value


def _url(env: Mapping[str, str | None], name: str, schemes: tuple[str, ...]) -> str:
    value = _require(env, name)
    parts = urlsplit(value)
    if parts.scheme not in schemes or not parts.netloc:
        raise ConfigError(f"Invalid value for {name}: expected a URL with scheme {' or '.join(schemes)}")
    return value


def load_settings(env: Mapping[str, str | None]) -> Settings:
    """Validate a mapping of environment variables into Settings."""
    model = _require(env, "LEHMUS_MODEL")
    mode = env.get("INVESTIGATOR_DATA_MODE", "course")
    if mode not in ("course", "portfolio"):
        raise ConfigError("INVESTIGATOR_DATA_MODE must be course or portfolio")
    return Settings(
        portfolio=mode == "portfolio",
        lehmus_api_key=_require(env, "LEHMUS_API_KEY"),
        lehmus_base_url=_url(env, "LEHMUS_BASE_URL", ("https",)),
        lehmus_model=model,
        lead_model=_model_override(env, "LEHMUS_MODEL_LEAD", model),
        analyst_model=_model_override(env, "LEHMUS_MODEL_ANALYST", model),
        critic_model=_model_override(env, "LEHMUS_MODEL_CRITIC", model),
        mcp_url=_url(env, "MCP_URL", ("http", "https")),
        max_rounds=_positive_int(env, "MAX_ROUNDS"),
        max_llm_calls=_positive_int(env, "MAX_LLM_CALLS"),
        max_tool_calls=_positive_int(env, "MAX_TOOL_CALLS"),
        critic_max_queries=_positive_int(env, "CRITIC_MAX_QUERIES"),
        analyst_max_tool_calls=_positive_int(env, "ANALYST_MAX_TOOL_CALLS"),
        run_timeout_s=_positive_float(env, "RUN_TIMEOUT_S"),
        max_rows_to_model=_positive_int(env, "MAX_ROWS_TO_MODEL"),
        llm_timeout_s=_positive_float(env, "LLM_TIMEOUT_S"),
        seed_dir=_require(env, "SEED_DIR"),
        llm_retries=Settings.llm_retries if _optional(env, "LLM_RETRIES") else _non_negative_int(env, "LLM_RETRIES"),
        llm_recovery_max_s=(Settings.llm_recovery_max_s if _optional(env, "LLM_RECOVERY_MAX_S")
                            else _positive_float(env, "LLM_RECOVERY_MAX_S")),
    )


@cache
def get_settings() -> Settings:
    """Load settings once: `.env` values overlaid by the process environment."""
    env: dict[str, str | None] = dict(dotenv_values(ENV_FILE)) if ENV_FILE.is_file() else {}
    env.update(os.environ)
    return load_settings(env)
