"""Configuration loading and validation for the personal file assistant."""

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from assistant.errors import ConfigError

# Limits confirmed (not changed) by the live runs of 2026-12-19: see docs/transcripts/README.md.
# Only MAX_FILE_CHARS was reached (SC-10); the longest run used 4 of 10 steps.
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_MAX_READ_BYTES = 200_000
DEFAULT_MAX_FILE_CHARS = 6_000
DEFAULT_MAX_OBSERVATION_CHARS = 8_000
DEFAULT_MAX_LIST_ENTRIES = 200
DEFAULT_LLM_TIMEOUT_SECONDS = 30.0
DEFAULT_LLM_MAX_RETRIES = 2


@dataclass(frozen=True)
class Settings:
    """Immutable runtime configuration for the assistant."""

    llm_api_key: str = field(repr=False)
    model_name: str
    sandbox_root: Path
    max_iterations: int
    max_read_bytes: int
    max_file_chars: int
    max_observation_chars: int
    max_list_entries: int
    llm_timeout_seconds: float
    llm_max_retries: int


def _find_project_root() -> Path:
    """Walk up from this file to locate the directory containing pyproject.toml."""
    current = Path(__file__).resolve().parent
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file():
            return candidate
    raise ConfigError("Could not locate project root containing pyproject.toml.")


def _require_str(env: Mapping[str, str], name: str) -> str:
    """Return a non-empty string from env or raise ConfigError naming only the key."""
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        raise ConfigError(f"Missing or empty required environment variable: {name}")
    return raw.strip()


def _parse_int(env: Mapping[str, str], name: str, default: int, *, min_value: int = 1) -> int:
    """Parse an integer override from env, rejecting non-integers and out-of-range values."""
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    stripped = raw.strip()
    try:
        value = int(stripped)
    except ValueError:
        # `from None`: the ValueError text quotes the raw value, which must not leak.
        raise ConfigError(f"Environment variable {name} must be an integer.") from None
    if value < min_value:
        raise ConfigError(f"Environment variable {name} must be >= {min_value}.")
    return value


def _parse_positive_float(env: Mapping[str, str], name: str, default: float) -> float:
    """Parse a positive finite float override from env."""
    raw = env.get(name)
    if raw is None or raw.strip() == "":
        return default
    stripped = raw.strip()
    try:
        value = float(stripped)
    except ValueError:
        raise ConfigError(f"Environment variable {name} must be a number.") from None
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"Environment variable {name} must be a positive number.")
    return value


def _validate_sandbox_dir(raw_dir: str) -> Path:
    """Resolve and validate the sandbox root directory."""
    candidate = Path(raw_dir)
    if not candidate.is_absolute():
        candidate = _find_project_root() / candidate

    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError, ValueError):
        # OSError: missing path. RuntimeError: symlink loop (3.10). ValueError: NUL in path.
        # `from None`: their text contains the full path, which must not leak.
        raise ConfigError("SANDBOX_DIR does not exist or cannot be resolved.") from None

    if not resolved.is_dir():
        raise ConfigError("SANDBOX_DIR must be an existing directory.")

    if resolved.parent == resolved:
        raise ConfigError("SANDBOX_DIR cannot be a filesystem root.")

    try:
        home_resolved: Path | None = Path.home().resolve()
    except (OSError, RuntimeError, ValueError):
        # Home cannot be determined (e.g. a stripped container); the root check above still holds.
        home_resolved = None
    if home_resolved is not None and os.path.normcase(str(resolved)) == os.path.normcase(
        str(home_resolved)
    ):
        raise ConfigError("SANDBOX_DIR cannot be the user's home directory.")

    return resolved


def _read_environment() -> Mapping[str, str]:
    """Return the project's `.env` values overlaid by the process environment.

    Uses `dotenv_values` instead of `load_dotenv` so `os.environ` is never modified, and anchors
    the file to the project root so the result does not depend on the working directory.
    The process environment wins over `.env`, matching the usual dotenv convention.
    """
    file_values = dotenv_values(_find_project_root() / ".env", interpolate=False)
    merged: dict[str, str] = {k: v for k, v in file_values.items() if v is not None}
    merged.update(os.environ)
    return merged


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Load and validate Settings from the given mapping or .env + process environment."""
    source: Mapping[str, str] = _read_environment() if env is None else env

    llm_api_key = _require_str(source, "LLM_API_KEY")
    model_name = _require_str(source, "MODEL_NAME")
    sandbox_raw = _require_str(source, "SANDBOX_DIR")

    max_iterations = _parse_int(source, "MAX_ITERATIONS", DEFAULT_MAX_ITERATIONS)
    max_read_bytes = _parse_int(source, "MAX_READ_BYTES", DEFAULT_MAX_READ_BYTES)
    max_file_chars = _parse_int(source, "MAX_FILE_CHARS", DEFAULT_MAX_FILE_CHARS)
    max_observation_chars = _parse_int(
        source, "MAX_OBSERVATION_CHARS", DEFAULT_MAX_OBSERVATION_CHARS
    )
    max_list_entries = _parse_int(source, "MAX_LIST_ENTRIES", DEFAULT_MAX_LIST_ENTRIES)
    llm_timeout_seconds = _parse_positive_float(
        source, "LLM_TIMEOUT_SECONDS", DEFAULT_LLM_TIMEOUT_SECONDS
    )
    llm_max_retries = _parse_int(source, "LLM_MAX_RETRIES", DEFAULT_LLM_MAX_RETRIES, min_value=0)

    if max_file_chars > max_observation_chars:
        raise ConfigError("MAX_FILE_CHARS must be less than or equal to MAX_OBSERVATION_CHARS.")

    sandbox_root = _validate_sandbox_dir(sandbox_raw)

    return Settings(
        llm_api_key=llm_api_key,
        model_name=model_name,
        sandbox_root=sandbox_root,
        max_iterations=max_iterations,
        max_read_bytes=max_read_bytes,
        max_file_chars=max_file_chars,
        max_observation_chars=max_observation_chars,
        max_list_entries=max_list_entries,
        llm_timeout_seconds=llm_timeout_seconds,
        llm_max_retries=llm_max_retries,
    )
