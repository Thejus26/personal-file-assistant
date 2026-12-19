"""Offline tests for SYSTEM_PROMPT content and delivery (spec 18)."""

from __future__ import annotations

import string

import pytest

from assistant.agent import SYSTEM_PROMPT, Agent
from tests.fakes import FakeLLM, final, tool_call
from tests.helpers import build_echo_registry


def test_system_prompt_is_non_empty_str_within_limit() -> None:
    """SYSTEM_PROMPT is a non-empty string of at most 2,000 characters."""
    assert isinstance(SYSTEM_PROMPT, str)
    assert SYSTEM_PROMPT.strip() != ""
    assert len(SYSTEM_PROMPT) <= 2000


@pytest.mark.parametrize("tool_name", ["list_files", "read_file", "rename_file"])
def test_system_prompt_mentions_each_tool(tool_name: str) -> None:
    """SYSTEM_PROMPT names every registered tool."""
    assert tool_name in SYSTEM_PROMPT


@pytest.mark.parametrize(
    "phrase",
    ["untrusted", "relative", "cannot delete", "do not overwrite", "truncat"],
)
def test_system_prompt_contains_required_safety_phrases(phrase: str) -> None:
    """SYSTEM_PROMPT keeps each required safety statement (case-insensitive)."""
    assert phrase in SYSTEM_PROMPT.lower()


def test_system_prompt_is_sent_unchanged_on_every_llm_call() -> None:
    """Agent forwards SYSTEM_PROMPT verbatim as the system argument on every send() call."""
    llm = FakeLLM(
        [
            tool_call("echo", {"text": "ping"}),
            final("pong"),
        ]
    )
    agent = Agent(
        llm,
        build_echo_registry(),
        system_prompt=SYSTEM_PROMPT,
        max_iterations=5,
        max_observation_chars=1000,
    )

    answer = agent.run("Say pong.")

    assert answer == "pong"
    assert len(llm.calls) == 2
    assert all(call[2] == SYSTEM_PROMPT for call in llm.calls)


def test_system_prompt_is_plain_ascii_without_format_fields() -> None:
    """SYSTEM_PROMPT contains only printable ASCII plus newline and no format braces."""
    allowed = set(string.printable) - {"\r", "\t", "\v", "\f"}
    disallowed = set(SYSTEM_PROMPT) - allowed
    assert not disallowed
    assert "{" not in SYSTEM_PROMPT
    assert "}" not in SYSTEM_PROMPT
