"""Dispatch tests for Agent: tool calls, multi-turn history, bounds, and real tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from assistant.agent import Agent
from assistant.config import Settings
from assistant.errors import MaxIterationsError, UnknownToolError
from assistant.models import LLMResponse, Message, ToolRequest, ToolResult, ToolSchema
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


def test_single_tool_call_then_answer() -> None:
    """One tool call runs and its result is returned to the model before the final answer."""
    executed: list[str] = []
    registry = build_echo_registry(log=executed)
    llm = FakeLLM(
        [
            tool_call("echo", {"text": "hello"}, id="c1"),
            final("Echoed hello."),
        ]
    )
    agent = Agent(
        llm,
        registry,
        system_prompt="Use tools.",
        max_iterations=5,
        max_observation_chars=1000,
    )

    answer = agent.run("Say hello")

    assert answer == "Echoed hello."
    assert executed == ["hello"]
    assert agent.history == (
        Message.user("Say hello"),
        Message.assistant("", (ToolRequest(id="c1", name="echo", arguments={"text": "hello"}),)),
        Message.tool(ToolResult(tool_call_id="c1", content="echo:hello")),
        Message.assistant("Echoed hello."),
    )
    assert_history_valid(agent.history)


def test_two_tool_calls_in_one_reply_run_in_order() -> None:
    """US-3: multiple tool requests in one reply execute sequentially in order."""
    executed: list[str] = []
    registry = build_echo_registry(log=executed)
    req1 = ToolRequest(id="c1", name="echo", arguments={"text": "first"})
    req2 = ToolRequest(id="c2", name="echo", arguments={"text": "second"})
    llm = FakeLLM(
        [
            tool_calls(req1, req2, text="Running both."),
            final("Done both."),
        ]
    )
    agent = Agent(
        llm,
        registry,
        system_prompt="Use tools.",
        max_iterations=5,
        max_observation_chars=1000,
    )

    answer = agent.run("Run two echoes")

    assert answer == "Done both."
    assert executed == ["first", "second"]
    assert agent.history == (
        Message.user("Run two echoes"),
        Message.assistant("Running both.", (req1, req2)),
        Message.tool(ToolResult(tool_call_id="c1", content="echo:first")),
        Message.tool(ToolResult(tool_call_id="c2", content="echo:second")),
        Message.assistant("Done both."),
    )
    assert_history_valid(agent.history)


def test_three_consecutive_tool_turns_and_exact_llm_calls() -> None:
    """Each LLM call receives the exact growing history, system prompt, and tool schemas."""
    executed: list[str] = []
    registry = build_echo_registry(log=executed)
    expected_schemas = registry.schemas()
    req1 = ToolRequest(id="c1", name="echo", arguments={"text": "step1"})
    req2 = ToolRequest(id="c2", name="echo", arguments={"text": "step2"})
    req3 = ToolRequest(id="c3", name="echo", arguments={"text": "step3"})
    llm = FakeLLM(
        [
            LLMResponse(text="", tool_requests=(req1,)),
            LLMResponse(text="Intermediate note.", tool_requests=(req2,)),
            LLMResponse(text="", tool_requests=(req3,)),
            final("All three done."),
        ]
    )
    agent = Agent(
        llm,
        registry,
        system_prompt="SYS",
        max_iterations=5,
        max_observation_chars=1000,
    )

    answer = agent.run("Go")

    assert answer == "All three done."
    assert executed == ["step1", "step2", "step3"]
    assert len(llm.calls) == 4

    for messages, schemas, system in llm.calls:
        assert system == "SYS"
        assert schemas == expected_schemas
        assert_history_valid(messages)

    assert llm.calls[0][0] == (Message.user("Go"),)
    assert llm.calls[1][0] == (
        Message.user("Go"),
        Message.assistant("", (req1,)),
        Message.tool(ToolResult(tool_call_id="c1", content="echo:step1")),
    )
    assert llm.calls[2][0] == (
        Message.user("Go"),
        Message.assistant("", (req1,)),
        Message.tool(ToolResult(tool_call_id="c1", content="echo:step1")),
        Message.assistant("Intermediate note.", (req2,)),
        Message.tool(ToolResult(tool_call_id="c2", content="echo:step2")),
    )
    assert llm.calls[3][0] == (
        Message.user("Go"),
        Message.assistant("", (req1,)),
        Message.tool(ToolResult(tool_call_id="c1", content="echo:step1")),
        Message.assistant("Intermediate note.", (req2,)),
        Message.tool(ToolResult(tool_call_id="c2", content="echo:step2")),
        Message.assistant("", (req3,)),
        Message.tool(ToolResult(tool_call_id="c3", content="echo:step3")),
    )
    assert_history_valid(agent.history)


def test_same_call_twice_in_a_row_executes_both_times() -> None:
    """Identical consecutive tool requests are each executed (no repeat guard)."""
    executed: list[str] = []
    registry = build_echo_registry(log=executed)
    llm = FakeLLM(
        [
            tool_call("echo", {"text": "same"}, id="c1"),
            tool_call("echo", {"text": "same"}, id="c2"),
            final("Repeated."),
        ]
    )
    agent = Agent(
        llm,
        registry,
        system_prompt="SYS",
        max_iterations=5,
        max_observation_chars=1000,
    )

    assert agent.run("Repeat") == "Repeated."
    assert executed == ["same", "same"]
    assert_history_valid(agent.history)


def test_bounded_loop_never_exceeds_max_iterations() -> None:
    """A model that keeps calling tools is stopped after max_iterations calls."""
    llm = FakeLLM([tool_call("echo", {"text": f"t{i}"}, id=f"c{i}") for i in range(10)])
    agent = Agent(
        llm,
        build_echo_registry(),
        system_prompt="SYS",
        max_iterations=3,
        max_observation_chars=1000,
    )

    with pytest.raises(MaxIterationsError) as exc_info:
        agent.run("Loop forever")

    assert exc_info.value.iterations == 3
    assert len(llm.calls) == 3
    assert_history_valid(agent.history)


def test_final_answer_on_the_last_allowed_iteration_succeeds() -> None:
    """With max_iterations=2, a tool turn followed by a final answer is within the bound."""
    llm = FakeLLM([tool_call("echo", {"text": "x"}, id="c1"), final("done")])
    agent = Agent(
        llm,
        build_echo_registry(),
        system_prompt="SYS",
        max_iterations=2,
        max_observation_chars=1000,
    )

    assert agent.run("Go") == "done"
    assert len(llm.calls) == 2
    assert_history_valid(agent.history)


def test_tool_error_propagates_and_rolls_back_the_failed_run() -> None:
    """Temporary spec 14 behavior: ToolError propagates, but history stays valid.

    Spec 15 replaces this with an error observation returned to the model.
    """
    llm = FakeLLM([final("Prior answer"), tool_call("missing_tool", {}, id="c1")])
    agent = Agent(
        llm,
        build_echo_registry(),
        system_prompt="SYS",
        max_iterations=3,
        max_observation_chars=1000,
    )
    agent.run("Prior question")
    before = agent.history

    with pytest.raises(UnknownToolError):
        agent.run("Call unknown tool")

    assert agent.history == before
    assert_history_valid(agent.history)


def test_tool_error_mid_reply_leaves_no_dangling_tool_requests() -> None:
    """[ok, unknown] in one reply: the earlier tool ran, but history has no half-answered turn."""
    ran: list[str] = []
    llm = FakeLLM(
        [
            tool_calls(
                ToolRequest(id="c1", name="echo", arguments={"text": "first"}),
                ToolRequest(id="c2", name="missing_tool", arguments={}),
            ),
            final("recovered"),
        ]
    )
    agent = Agent(
        llm,
        build_echo_registry(ran),
        system_prompt="SYS",
        max_iterations=3,
        max_observation_chars=1000,
    )

    with pytest.raises(UnknownToolError):
        agent.run("Two calls, one bad")

    assert ran == ["first"]
    assert agent.history == ()

    # The agent is still usable: the next run sends a valid history to the model.
    assert agent.run("Try again") == "recovered"
    assert_history_valid(llm.calls[-1][0])
    assert_history_valid(agent.history)


def test_keyboard_interrupt_during_dispatch_rolls_back_history() -> None:
    """A BaseException raised by a tool is not swallowed and leaves a valid history."""

    def _interrupt(args: dict[str, Any]) -> str:
        raise KeyboardInterrupt

    registry = ToolRegistry()
    registry.register(
        ToolSchema(
            name="slow",
            description="A tool that gets interrupted.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        _interrupt,
    )
    llm = FakeLLM([tool_call("slow", {}, id="c1")])
    agent = Agent(
        llm,
        registry,
        system_prompt="SYS",
        max_iterations=3,
        max_observation_chars=1000,
    )

    with pytest.raises(KeyboardInterrupt):
        agent.run("Interrupt me")

    assert agent.history == ()


def test_real_tools_list_then_read_leaves_sandbox_unchanged(sandbox: Sandbox) -> None:
    """US-2: list_files -> read_file -> final answer with the real default registry."""
    before = sandbox.snapshot()
    registry = build_default_registry(_settings_for_sandbox(sandbox.root))
    llm = FakeLLM(
        [
            tool_call("list_files", {}, id="c1"),
            tool_call("read_file", {"path": "notes.txt"}, id="c2"),
            final("notes.txt lists project ideas."),
        ]
    )
    agent = Agent(
        llm,
        registry,
        system_prompt="Stay inside the sandbox.",
        max_iterations=5,
        max_observation_chars=8_000,
    )

    answer = agent.run("What is in notes.txt?")

    assert answer == "notes.txt lists project ideas."
    assert len(llm.calls) == 3
    tool_messages = [m for m in agent.history if m.role == "tool"]
    assert len(tool_messages) == 2
    assert "notes.txt" in tool_messages[0].content
    assert "Project ideas" in tool_messages[1].content
    assert_history_valid(agent.history)
    sandbox.assert_unchanged(before)
