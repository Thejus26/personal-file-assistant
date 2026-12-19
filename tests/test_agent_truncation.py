"""Offline tests for bounded tool observations in Agent."""

from __future__ import annotations

import re
import time
from typing import Any

import pytest

from assistant.agent import _TRUNCATION_MARKER, Agent, _truncate
from assistant.errors import ToolError
from assistant.models import ToolRequest, ToolSchema
from assistant.tools._text import TRUNCATION_MARKER_TEMPLATE
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final, tool_call, tool_calls

_MARKER_RE = re.compile(r"\n\.\.\. \[truncated, (\d+) more characters\]$")
_SYSTEM_PROMPT = "You are a helpful file assistant."
# Wall-clock timing is noisy, so the speed test is a regression guard with a generous bound.
# The spec target is under 10 ms; a per-character Python loop over 1M characters takes far longer.
_PERF_GUARD_MS = 100.0


def _build_return_registry(value: str | Exception, name: str = "produce") -> ToolRegistry:
    """Build a ToolRegistry with one tool that returns a fixed string or raises."""
    registry = ToolRegistry()
    schema = ToolSchema(
        name=name,
        description="Return a configured string or raise an error.",
        parameters={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    )

    def _handler(_args: dict[str, Any]) -> str:
        if isinstance(value, Exception):
            raise value
        return value

    registry.register(schema, _handler)
    return registry


def _build_emit_registry() -> ToolRegistry:
    """Build a ToolRegistry whose ``emit`` tool returns ``size`` characters of ``q``."""
    registry = ToolRegistry()
    schema = ToolSchema(
        name="emit",
        description="Return a string of the requested size.",
        parameters={
            "type": "object",
            "properties": {"size": {"type": "integer"}},
            "required": ["size"],
            "additionalProperties": False,
        },
    )

    def _handler(args: dict[str, Any]) -> str:
        return "q" * int(args["size"])

    registry.register(schema, _handler)
    return registry


def _make_agent(
    llm: FakeLLM,
    registry: ToolRegistry,
    *,
    max_observation_chars: int,
    max_iterations: int = 5,
) -> Agent:
    return Agent(
        llm,
        registry,
        system_prompt=_SYSTEM_PROMPT,
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
    )


def test_truncate_under_at_and_over_limit() -> None:
    limit = 10
    under = "a" * (limit - 1)
    exact = "b" * limit
    over = "c" * (limit + 1)

    assert _truncate(under, limit) == under
    assert _truncate(exact, limit) == exact
    assert _truncate(over, limit) == f"{over[:limit]}\n... [truncated, 1 more characters]"


def test_truncate_empty_string_unchanged() -> None:
    assert _truncate("", 1) == ""
    assert _truncate("", 100) == ""


def test_marker_matches_tool_helper_marker() -> None:
    # The wording is duplicated on purpose (agent.py must not import tool modules), so this
    # test is the only thing that notices if the two copies drift apart.
    assert _TRUNCATION_MARKER == TRUNCATION_MARKER_TEMPLATE


def test_truncate_marker_count_matches_removed_chars() -> None:
    original = "0123456789" * 5 + "xyz"  # 53 chars
    limit = 20

    result = _truncate(original, limit)
    match = _MARKER_RE.search(result)
    assert match is not None
    assert int(match.group(1)) == len(original) - limit
    assert result[:limit] == original[:limit]


def test_agent_run_truncates_one_million_char_output() -> None:
    big = "a" * 1_000_000
    limit = 500
    expected = f"{big[:limit]}{_TRUNCATION_MARKER.format(n=1_000_000 - limit)}"

    assert _truncate(big, limit) == expected

    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _build_return_registry(big), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert_history_valid(agent.history)

    tool_msg = agent.history[2]
    assert tool_msg.role == "tool"
    assert tool_msg.content == expected
    assert len(tool_msg.content) == limit + len(_TRUNCATION_MARKER.format(n=1_000_000 - limit))

    match = _MARKER_RE.search(tool_msg.content)
    assert match is not None
    assert int(match.group(1)) == len(big) - limit

    # The model's next call receives the truncated tool text, not the original.
    assert len(llm.calls) == 2
    sent_messages = llm.calls[1][0]
    sent_tool_msg = sent_messages[2]
    assert sent_tool_msg.role == "tool"
    assert sent_tool_msg.content == expected
    assert len(sent_tool_msg.content) < len(big)


def test_truncate_one_million_chars_regression_guard() -> None:
    """Guard against a slowdown on 1M characters; it does not prove the 10 ms target."""
    big = "a" * 1_000_000
    limit = 500
    expected = f"{big[:limit]}{_TRUNCATION_MARKER.format(n=1_000_000 - limit)}"

    # Warm up once, then keep the best of 5 so one scheduler or GC hiccup cannot fail the test.
    _truncate(big, limit)
    timings_ms = []
    for _ in range(5):
        start = time.perf_counter()
        result = _truncate(big, limit)
        timings_ms.append((time.perf_counter() - start) * 1000)

    assert result == expected
    assert min(timings_ms) < _PERF_GUARD_MS


def test_agent_run_stores_empty_tool_output_unchanged() -> None:
    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("ok")])
    agent = _make_agent(llm, _build_return_registry(""), max_observation_chars=20)

    assert agent.run("go") == "ok"
    assert_history_valid(agent.history)
    assert agent.history[2].content == ""


def test_overlong_tool_error_keeps_is_error() -> None:
    # Message.tool drops is_error, so check ToolResult directly through _dispatch.
    limit = 25
    full_error = f"Error: {'x' * 200}"
    expected = f"{full_error[:limit]}{_TRUNCATION_MARKER.format(n=len(full_error) - limit)}"

    registry = _build_return_registry(ToolError("x" * 200))
    agent = _make_agent(FakeLLM([]), registry, max_observation_chars=limit)

    result = agent._dispatch(ToolRequest(id="c0", name="produce", arguments={}))
    assert result.is_error is True
    assert result.content == expected


def test_overlong_tool_error_is_truncated_in_history_and_next_call() -> None:
    limit = 25
    full_error = f"Error: {'x' * 200}"
    expected = f"{full_error[:limit]}{_TRUNCATION_MARKER.format(n=len(full_error) - limit)}"

    registry = _build_return_registry(ToolError("x" * 200))
    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("handled")])
    agent = _make_agent(llm, registry, max_observation_chars=limit)

    assert agent.run("go") == "handled"
    assert_history_valid(agent.history)
    assert agent.history[2].content == expected
    assert llm.calls[1][0][2].content == expected


def test_tool_supplied_marker_at_or_under_limit_is_unchanged() -> None:
    fake_marker = _TRUNCATION_MARKER.format(n=42)
    payload = f"partial{fake_marker}"
    limit = len(payload)

    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _build_return_registry(payload), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert_history_valid(agent.history)
    assert agent.history[2].content == payload


def test_tool_supplied_marker_over_limit_is_truncated_again() -> None:
    fake_marker = _TRUNCATION_MARKER.format(n=42)
    payload = f"partial content{fake_marker}"
    limit = len(payload) - 5
    expected = f"{payload[:limit]}{_TRUNCATION_MARKER.format(n=5)}"

    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _build_return_registry(payload), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert_history_valid(agent.history)
    assert agent.history[2].content == expected


@pytest.mark.parametrize("limit", [1, 10])
def test_agent_run_truncates_text_one_over_limit(limit: int) -> None:
    payload = "z" * (limit + 1)
    expected = f"{payload[:limit]}\n... [truncated, 1 more characters]"

    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _build_return_registry(payload), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert agent.history[2].content == expected
    assert llm.calls[1][0][2].content == expected


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_agent_run_at_default_limit_boundary(delta: int) -> None:
    limit = 8_000
    payload = "k" * (limit + delta)
    if delta <= 0:
        expected = payload
    else:
        expected = f"{payload[:limit]}\n... [truncated, 1 more characters]"

    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _build_return_registry(payload), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert agent.history[2].content == expected
    assert llm.calls[1][0][2].content == expected


def test_multi_tool_turn_truncates_each_result_independently() -> None:
    limit = 20
    llm = FakeLLM(
        [
            tool_calls(
                ToolRequest(id="c1", name="emit", arguments={"size": 30}),
                ToolRequest(id="c2", name="emit", arguments={"size": 100}),
                ToolRequest(id="c3", name="emit", arguments={"size": 5}),
            ),
            final("done"),
        ]
    )
    agent = _make_agent(llm, _build_emit_registry(), max_observation_chars=limit)

    assert agent.run("go") == "done"
    assert_history_valid(agent.history)

    first, second, third = (agent.history[i].content for i in (2, 3, 4))
    assert first == "q" * limit + "\n... [truncated, 10 more characters]"
    assert second == "q" * limit + "\n... [truncated, 80 more characters]"
    assert third == "q" * 5
    assert [m.content for m in llm.calls[1][0][2:5]] == [first, second, third]


@pytest.mark.parametrize("extra", [0, 50])
def test_short_tool_error_is_stored_unchanged(extra: int) -> None:
    full_error = "Error: boom"
    limit = len(full_error) + extra

    registry = _build_return_registry(ToolError("boom"))
    llm = FakeLLM([tool_call("produce", {}, id="c1"), final("handled")])
    agent = _make_agent(llm, registry, max_observation_chars=limit)

    assert agent.run("go") == "handled"
    assert agent.history[2].content == full_error
    assert llm.calls[1][0][2].content == full_error
