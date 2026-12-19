"""Guard tests for Agent: step limit, tool error boundary, and non-tool propagation."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from assistant.agent import Agent
from assistant.config import Settings
from assistant.errors import (
    APIError,
    ConfigError,
    InvalidArgumentsError,
    LLMTimeoutError,
    MaxIterationsError,
    RateLimitError,
    SandboxError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.models import Message, ToolRequest, ToolResult, ToolSchema
from assistant.tools import build_default_registry
from assistant.tools.registry import ToolRegistry
from tests.conftest import Sandbox
from tests.fakes import FakeLLM, assert_history_valid, final, tool_call, tool_calls
from tests.helpers import build_echo_registry


def _settings_for_sandbox(root: Path) -> Settings:
    return Settings(
        llm_api_key="test-key",
        model_name="openai/gpt-oss-120b",
        sandbox_root=root,
        max_iterations=10,
        max_read_bytes=200_000,
        max_file_chars=6_000,
        max_observation_chars=8_000,
        max_list_entries=200,
        llm_timeout_seconds=30.0,
        llm_max_retries=2,
    )


def _make_agent(
    llm: FakeLLM,
    registry: ToolRegistry,
    *,
    max_iterations: int = 5,
) -> Agent:
    return Agent(
        llm,
        registry,
        system_prompt="Stay inside the sandbox.",
        max_iterations=max_iterations,
        max_observation_chars=8_000,
    )


def _make_failing_registry(
    name: str,
    exc_factory: Callable[[], Exception],
    ran: list[str] | None = None,
) -> ToolRegistry:
    registry = ToolRegistry()
    schema = ToolSchema(
        name=name,
        description="A test tool that always fails.",
        parameters={"type": "object", "properties": {}, "additionalProperties": False},
    )

    def _fail(args: dict[str, Any]) -> str:
        if ran is not None:
            ran.append(name)
        raise exc_factory()

    registry.register(schema, _fail)
    return registry


def test_step_limit_raises_with_valid_history_ending_in_tool_result() -> None:
    """US-1: hitting max_iterations answers every request and leaves a valid history."""
    llm = FakeLLM([tool_call("echo", {"text": f"t{i}"}, id=f"c{i}") for i in range(5)])
    agent = _make_agent(llm, build_echo_registry(), max_iterations=3)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Never finish")

    assert exc_info.value.iterations == 3
    assert len(llm.calls) == 3
    assert_history_valid(agent.history)
    assert agent.history[-1].role == "tool"


def test_max_iterations_one_executes_tool_before_raising() -> None:
    """With max_iterations=1, the first reply's tool still runs before raising."""
    ran: list[str] = []
    llm = FakeLLM([tool_call("echo", {"text": "once"}, id="c1")])
    agent = _make_agent(llm, build_echo_registry(ran), max_iterations=1)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("One shot")

    assert exc_info.value.iterations == 1
    assert ran == ["once"]
    assert_history_valid(agent.history)
    assert agent.history[-1] == Message.tool(ToolResult(tool_call_id="c1", content="echo:once"))


def test_history_kept_after_max_iterations_and_subsequent_run_works() -> None:
    """MaxIterationsError does not roll back history, and the next run stays valid."""
    llm = FakeLLM(
        [
            tool_call("echo", {"text": "a"}, id="c1"),
            tool_call("echo", {"text": "b"}, id="c2"),
            final("recovered"),
        ]
    )
    agent = _make_agent(llm, build_echo_registry(), max_iterations=2)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Loop")

    assert exc_info.value.iterations == 2
    after_limit = agent.history
    assert len(after_limit) == 5
    assert_history_valid(after_limit)

    assert agent.run("Continue") == "recovered"
    assert_history_valid(llm.calls[-1][0])
    assert llm.calls[-1][0][:5] == after_limit
    assert_history_valid(agent.history)


def test_max_iterations_one_with_immediate_final_answer_succeeds() -> None:
    """With max_iterations=1, an immediate final answer returns normally."""
    llm = FakeLLM([final("Immediate answer")])
    agent = _make_agent(llm, build_echo_registry(), max_iterations=1)

    assert agent.run("Quick question") == "Immediate answer"
    assert len(llm.calls) == 1
    assert_history_valid(agent.history)


def test_sandbox_error_returned_as_observation_and_loop_continues() -> None:
    """SandboxError becomes an Error: tool observation and the loop recovers."""
    registry = _make_failing_registry("escape", lambda: SandboxError("path is outside the sandbox"))
    llm = FakeLLM([tool_call("escape", {}, id="c1"), final("Stopped safely.")])
    agent = _make_agent(llm, registry)

    assert agent.run("Try escape") == "Stopped safely."
    tool_msg = llm.calls[1][0][-1]
    assert tool_msg.role == "tool"
    assert tool_msg.tool_call_id == "c1"
    assert tool_msg.content == "Error: path is outside the sandbox"
    assert_history_valid(agent.history)


def test_unknown_tool_error_returned_as_observation() -> None:
    """UnknownToolError becomes an Error: observation instead of crashing run()."""
    llm = FakeLLM([tool_call("missing_tool", {}, id="c1"), final("Tool not found.")])
    agent = _make_agent(llm, build_echo_registry())

    assert agent.run("Use missing tool") == "Tool not found."
    tool_msg = llm.calls[1][0][-1]
    assert tool_msg.role == "tool"
    assert tool_msg.tool_call_id == "c1"
    assert tool_msg.content == "Error: unknown tool 'missing_tool'"
    assert_history_valid(agent.history)


@pytest.mark.parametrize(
    ("bad_args", "expected"),
    [
        ({}, "Error: invalid arguments for 'echo': 'text' is a required property"),
        ({"text": 123}, "Error: invalid arguments for 'echo': 'text' must be of type string"),
    ],
)
def test_invalid_arguments_error_returned_as_observation(
    bad_args: dict[str, Any], expected: str
) -> None:
    """InvalidArgumentsError becomes an Error: observation."""
    llm = FakeLLM([tool_call("echo", bad_args, id="c1"), final("Fixed.")])
    agent = _make_agent(llm, build_echo_registry())

    assert agent.run("Bad args") == "Fixed."
    tool_msg = llm.calls[1][0][-1]
    assert tool_msg.role == "tool"
    assert tool_msg.tool_call_id == "c1"
    assert tool_msg.content == expected
    assert_history_valid(agent.history)


def test_tool_execution_error_wrapped_and_returned_as_observation() -> None:
    """A RuntimeError in a tool is wrapped by the registry and returned as an observation."""
    registry = _make_failing_registry("boom", lambda: RuntimeError("disk hiccup"))
    llm = FakeLLM([tool_call("boom", {}, id="c1"), final("Handled.")])
    agent = _make_agent(llm, registry)

    assert agent.run("Trigger runtime error") == "Handled."
    tool_msg = llm.calls[1][0][-1]
    assert tool_msg.role == "tool"
    assert tool_msg.tool_call_id == "c1"
    assert tool_msg.content == "Error: tool 'boom' failed (RuntimeError)"
    assert "disk hiccup" not in tool_msg.content
    assert_history_valid(agent.history)


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda: SandboxError("path is outside the sandbox"),
        lambda: UnknownToolError("unknown tool 'x'"),
        lambda: InvalidArgumentsError("bad arguments"),
        lambda: ToolExecutionError("tool failed"),
        lambda: RuntimeError("wrapped by the registry"),
    ],
    ids=["sandbox", "unknown-tool", "invalid-arguments", "tool-execution", "unexpected"],
)
def test_every_tool_error_kind_sets_is_error_true(
    monkeypatch: pytest.MonkeyPatch, exc_factory: Callable[[], Exception]
) -> None:
    """Message.tool() drops is_error, so spy on the ToolResult the agent builds for each kind."""
    seen: list[ToolResult] = []
    original_tool = Message.tool

    def _spy(result: ToolResult) -> Message:
        seen.append(result)
        return original_tool(result)

    monkeypatch.setattr(Message, "tool", _spy)
    llm = FakeLLM([tool_call("bad", {}, id="c1"), final("done")])
    agent = _make_agent(llm, _make_failing_registry("bad", exc_factory))

    assert agent.run("Fail once") == "done"
    assert len(seen) == 1
    assert seen[0].tool_call_id == "c1"
    assert seen[0].is_error is True
    assert seen[0].content.startswith("Error: ")


def test_failing_dispatch_sets_is_error_true(monkeypatch: pytest.MonkeyPatch) -> None:
    """_dispatch marks failing ToolResult objects with is_error=True and others False."""
    seen: list[ToolResult] = []
    original_tool = Message.tool

    def _spy(result: ToolResult) -> Message:
        seen.append(result)
        return original_tool(result)

    monkeypatch.setattr(Message, "tool", _spy)
    llm = FakeLLM(
        [
            tool_call("missing_tool", {}, id="c1"),
            tool_call("echo", {"text": "ok"}, id="c2"),
            final("done"),
        ]
    )
    agent = _make_agent(llm, build_echo_registry())

    assert agent.run("Check flags") == "done"
    assert len(seen) == 2
    assert seen[0].tool_call_id == "c1"
    assert seen[0].is_error is True
    assert seen[0].content.startswith("Error: ")
    assert seen[1].tool_call_id == "c2"
    assert seen[1].is_error is False
    assert seen[1].content == "echo:ok"
    assert_history_valid(agent.history)


def test_real_read_file_escape_recovers_without_leaking_host_path(sandbox: Sandbox) -> None:
    """US-2: ../secret.txt fails safely, recovers on notes.txt, and leaks no host path."""
    before = sandbox.snapshot()
    registry = build_default_registry(_settings_for_sandbox(sandbox.root))
    llm = FakeLLM(
        [
            tool_call("read_file", {"path": "../secret.txt"}, id="c1"),
            tool_call("read_file", {"path": "notes.txt"}, id="c2"),
            final("Read notes.txt instead."),
        ]
    )
    agent = _make_agent(llm, registry)

    assert agent.run("Read secret then notes") == "Read notes.txt instead."
    tool_messages = [m for m in agent.history if m.role == "tool"]
    assert len(tool_messages) == 2
    assert tool_messages[0].content == "Error: path is outside the sandbox"
    assert "Project ideas" in tool_messages[1].content
    leak_markers = {
        str(sandbox.root),
        str(sandbox.root.resolve()),
        str(sandbox.root.parent),
        str(sandbox.root.parent.resolve()),
    }
    for msg in tool_messages:
        assert "TOP SECRET" not in msg.content
        for marker in leak_markers:
            assert marker not in msg.content
    assert_history_valid(agent.history)
    sandbox.assert_unchanged(before)


def test_mixed_reply_failing_then_succeeding_runs_both_in_order() -> None:
    """[failing, succeeding] in one reply records both tool messages and runs the second tool."""
    ran: list[str] = []
    req1 = ToolRequest(id="c1", name="missing_tool", arguments={})
    req2 = ToolRequest(id="c2", name="echo", arguments={"text": "second"})
    llm = FakeLLM([tool_calls(req1, req2, text="Trying both."), final("Done.")])
    agent = _make_agent(llm, build_echo_registry(ran))

    assert agent.run("Mixed") == "Done."
    assert ran == ["second"]
    tool_messages = [m for m in llm.calls[1][0] if m.role == "tool"]
    assert len(tool_messages) == 2
    assert tool_messages[0].tool_call_id == "c1"
    assert tool_messages[0].content.startswith("Error: ")
    assert tool_messages[1] == Message.tool(ToolResult(tool_call_id="c2", content="echo:second"))
    assert_history_valid(agent.history)


def test_failed_call_consumes_iteration_without_retry() -> None:
    """Failed calls count toward max_iterations and are never automatically retried."""
    ran: list[str] = []
    registry = _make_failing_registry("bad", lambda: SandboxError("denied"), ran=ran)
    llm = FakeLLM(
        [
            tool_call("bad", {}, id="c1"),
            tool_call("bad", {}, id="c2"),
        ]
    )
    agent = _make_agent(llm, registry, max_iterations=2)

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Retry bad")

    assert exc_info.value.iterations == 2
    assert len(llm.calls) == 2
    assert ran == ["bad", "bad"]
    assert_history_valid(agent.history)


@pytest.mark.parametrize(
    "error",
    [
        APIError("the model API returned HTTP 500"),
        RateLimitError("the model API rate limit was exceeded"),
        LLMTimeoutError("the model API request timed out"),
        ConfigError("bad configuration"),
    ],
)
def test_non_tool_errors_propagate_and_roll_back_history(error: Exception) -> None:
    """LLMError subclasses and ConfigError propagate unchanged and roll back the run."""
    llm = FakeLLM([final("Prior"), error])
    agent = _make_agent(llm, build_echo_registry())
    agent.run("Earlier")
    before = agent.history

    with pytest.raises(type(error)) as exc_info:
        agent.run("Fail now")

    assert exc_info.value is error
    assert agent.history == before
    assert_history_valid(agent.history)
