"""Core unit tests for Agent: validation, history, reset, direct answer, and rollback."""

from __future__ import annotations

import pytest

from assistant.agent import Agent
from assistant.errors import APIError, LLMError, LLMTimeoutError, RateLimitError
from assistant.models import LLMResponse, Message
from assistant.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, assert_history_valid, final, tool_call
from tests.helpers import build_echo_registry


def _make_agent(
    llm: FakeLLM,
    registry: ToolRegistry | None = None,
    *,
    system_prompt: str = "Be helpful.",
    max_iterations: int = 5,
    max_observation_chars: int = 1000,
) -> Agent:
    return Agent(
        llm,
        registry if registry is not None else build_echo_registry(),
        system_prompt=system_prompt,
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
    )


@pytest.mark.parametrize("max_iterations", [0, -1])
def test_constructor_rejects_non_positive_max_iterations(max_iterations: int) -> None:
    """max_iterations must be at least 1."""
    with pytest.raises(ValueError, match="max_iterations"):
        _make_agent(FakeLLM([]), max_iterations=max_iterations)


@pytest.mark.parametrize("max_observation_chars", [0, -1])
def test_constructor_rejects_non_positive_max_observation_chars(
    max_observation_chars: int,
) -> None:
    """max_observation_chars must be at least 1."""
    with pytest.raises(ValueError, match="max_observation_chars"):
        _make_agent(FakeLLM([]), max_observation_chars=max_observation_chars)


@pytest.mark.parametrize("system_prompt", ["", "   ", "\n\t"])
def test_constructor_rejects_empty_system_prompt(system_prompt: str) -> None:
    """system_prompt must not be empty or whitespace only."""
    with pytest.raises(ValueError, match="system_prompt"):
        _make_agent(FakeLLM([]), system_prompt=system_prompt)


def test_direct_answer_no_tool() -> None:
    """US-1: model answers directly; history holds [user, assistant]."""
    llm = FakeLLM([final("I can list, read, and rename sandbox files.")])
    agent = _make_agent(llm)

    answer = agent.run("What can you do?")

    assert answer == "I can list, read, and rename sandbox files."
    assert agent.history == (
        Message.user("What can you do?"),
        Message.assistant("I can list, read, and rename sandbox files."),
    )
    assert len(llm.calls) == 1
    assert_history_valid(agent.history)


@pytest.mark.parametrize("bad_input", ["", "   ", "\n\t"])
def test_empty_or_whitespace_input_leaves_history_unchanged(bad_input: str) -> None:
    """Empty or whitespace-only input raises ValueError without modifying history."""
    llm = FakeLLM([final("Hello!")])
    agent = _make_agent(llm)

    with pytest.raises(ValueError, match="user_input"):
        agent.run(bad_input)
    assert agent.history == ()
    assert llm.calls == []

    agent.run("Hi")
    before = agent.history
    with pytest.raises(ValueError, match="user_input"):
        agent.run(bad_input)
    assert agent.history == before
    assert_history_valid(agent.history)


def test_conversation_continues_and_reset_clears_history() -> None:
    """Subsequent run() calls append to history; reset() clears it."""
    llm = FakeLLM([final("First reply"), final("Second reply"), final("Fresh start")])
    agent = _make_agent(llm)

    assert agent.run("First") == "First reply"
    assert agent.run("Second") == "Second reply"
    assert agent.history == (
        Message.user("First"),
        Message.assistant("First reply"),
        Message.user("Second"),
        Message.assistant("Second reply"),
    )
    assert_history_valid(agent.history)

    agent.reset()
    cleared: tuple[Message, ...] = agent.history
    assert cleared == ()
    assert agent.run("Third") == "Fresh start"
    restarted: tuple[Message, ...] = agent.history
    assert restarted == (
        Message.user("Third"),
        Message.assistant("Fresh start"),
    )
    assert_history_valid(restarted)


def test_history_property_returns_immutable_snapshot() -> None:
    """The returned history tuple is a snapshot unaffected by later runs."""
    llm = FakeLLM([final("One"), final("Two")])
    agent = _make_agent(llm)

    assert agent.run("First") == "One"
    snapshot = agent.history
    assert isinstance(snapshot, tuple)

    agent.run("Second")
    assert len(snapshot) == 2
    assert len(agent.history) == 4
    assert_history_valid(agent.history)


@pytest.mark.parametrize(
    "error",
    [
        APIError("the model API returned HTTP 500"),
        RateLimitError("the model API rate limit was exceeded"),
        LLMTimeoutError("the model API request timed out"),
    ],
)
def test_llm_error_on_first_call_rolls_back_history(error: LLMError) -> None:
    """LLMError on the first call restores history to its state before run."""
    llm = FakeLLM([final("Earlier answer"), error])
    agent = _make_agent(llm)
    agent.run("Earlier question")
    before = agent.history

    with pytest.raises(type(error)):
        agent.run("Will fail")

    assert agent.history == before
    assert_history_valid(agent.history)


def test_llm_error_on_first_run_rolls_back_to_empty_history() -> None:
    """LLMError on the very first run leaves a completely empty history."""
    agent = _make_agent(FakeLLM([APIError("the model API returned HTTP 500")]))

    with pytest.raises(APIError):
        agent.run("Will fail")

    assert agent.history == ()


def test_non_llm_error_from_send_propagates_and_rolls_back_history() -> None:
    """Other exception types are not swallowed, and the failed run leaves no user message."""
    agent = _make_agent(FakeLLM([final("Prior answer"), RuntimeError("boom")]))
    agent.run("Prior question")
    before = agent.history

    with pytest.raises(RuntimeError, match="^boom$"):
        agent.run("Will fail")

    assert agent.history == before
    assert_history_valid(agent.history)


def test_empty_reply_from_a_non_real_client_rolls_back_history() -> None:
    """A client that returns empty text and no tool requests fails cleanly, not half-done."""
    agent = _make_agent(FakeLLM([LLMResponse(text="")]))

    with pytest.raises(ValueError):
        agent.run("Will fail")

    assert agent.history == ()


def test_smallest_valid_limits_are_accepted() -> None:
    """max_iterations=1 and max_observation_chars=1 are valid and a direct answer works."""
    agent = _make_agent(FakeLLM([final("ok")]), max_iterations=1, max_observation_chars=1)

    assert agent.run("hi") == "ok"
    assert_history_valid(agent.history)


def test_llm_error_after_tool_turn_rolls_back_entire_run() -> None:
    """LLMError on a later iteration restores history to before the failed run()."""
    llm = FakeLLM(
        [
            final("Prior answer"),
            tool_call("echo", {"text": "ping"}),
            APIError("the model API returned HTTP 502"),
        ]
    )
    agent = _make_agent(llm)
    agent.run("Prior question")
    before = agent.history

    with pytest.raises(APIError):
        agent.run("Needs a tool then fails")

    assert agent.history == before
    assert_history_valid(agent.history)
