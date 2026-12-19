"""Opt-in live smoke test against the configured real LLM provider."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dotenv import dotenv_values

from assistant.config import load_settings
from assistant.llm import GroqLLMClient, build_llm_client
from assistant.models import Message

_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def _read_setting(name: str, file_values: dict[str, str | None]) -> str:
    """Read a setting from the process environment, falling back to .env values."""
    env_val = os.environ.get(name)
    if env_val is not None and env_val.strip():
        return env_val.strip()
    file_val = file_values.get(name)
    if file_val is not None and file_val.strip():
        return file_val.strip()
    return ""


@pytest.mark.live
def test_live_llm_replies_non_empty(tmp_path: Path) -> None:
    """Send a single-word prompt to the real LLM with no tools and expect non-empty text."""
    file_values = dotenv_values(_ENV_PATH, interpolate=False) if _ENV_PATH.is_file() else {}
    api_key = _read_setting("LLM_API_KEY", file_values)
    if not api_key:
        pytest.skip("LLM_API_KEY is not set; skipping live LLM smoke test.")

    model_name = _read_setting("MODEL_NAME", file_values)
    if not model_name:
        pytest.skip("MODEL_NAME is not set; skipping live LLM smoke test.")

    settings = load_settings(
        {
            "LLM_API_KEY": api_key,
            "MODEL_NAME": model_name,
            "SANDBOX_DIR": str(tmp_path),
        }
    )
    client = build_llm_client(settings)
    try:
        response = client.send(
            [Message.user("Reply with the single word: ready")],
            tools=[],
            system="",
        )
    finally:
        if isinstance(client, GroqLLMClient):
            client.close()

    assert response.text.strip() != "", f"Expected non-empty reply from model {model_name}."
