"""Tests for tests/fakes.py (FakeLLM, builders, and assert_history_valid)."""

from __future__ import annotations

import inspect
from collections.abc import Sequence
from typing import Protocol

import pytest

from assistant.models import LLMResponse, Message, ToolRequest, ToolResult, ToolSchema
from tests.conftest import Sandbox
from tests.fakes import FakeLLM, assert_history_valid, final, run_scripted, tool_call, tool_calls


class _LLMClientProtocol(Protocol):
    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        system: str,
    ) -> LLMResponse: ...


def test_fakellm_satisfies_protocol_and_records_calls() -> None:
    fake: _LLMClientProtocol = FakeLLM(
        [
            tool_call("list_files", {"path": "."}),
            final("All done."),
        ]
    )
    assert isinstance(fake, FakeLLM)

    msgs = [Message.user("list files")]
    tools = [ToolSchema(name="list_files", description="List", parameters={})]
    r1 = fake.send(msgs, tools, "sys")
    assert not r1.is_final
    assert r1.tool_requests[0].name == "list_files"

    # Mutate original lists to verify snapshot isolation
    msgs.append(Message.user("extra"))
    tools.clear()

    r2 = fake.send([Message.user("next")], [], "sys2")
    assert r2.is_final
    assert r2.text == "All done."

    assert len(fake.calls) == 2
    first_messages, first_tools, first_system = fake.calls[0]
    assert isinstance(first_messages, tuple)
    assert isinstance(first_tools, tuple)
    assert first_messages == (Message.user("list files"),)
    assert first_tools == (ToolSchema(name="list_files", description="List", parameters={}),)
    assert first_system == "sys"


def test_fakellm_send_signature_matches_llm_client_protocol() -> None:
    # Why: the project's mypy command only covers src/, so the structural check in the test
    # above is not enforced by the type checker. This runtime check catches signature drift.
    expected = inspect.signature(_LLMClientProtocol.send)
    actual = inspect.signature(FakeLLM.send)
    assert list(actual.parameters) == list(expected.parameters)


def test_fakellm_exhausted_raises_assertion_error() -> None:
    fake = FakeLLM([final("one"), final("two")])
    fake.send([Message.user("1")], [], "sys")
    fake.send([Message.user("2")], [], "sys")

    with pytest.raises(AssertionError, match="FakeLLM script exhausted"):
        fake.send([Message.user("3")], [], "sys")


def test_fakellm_exception_in_script_is_raised_and_recorded() -> None:
    fake = FakeLLM([RuntimeError("boom")])
    with pytest.raises(RuntimeError, match="boom"):
        fake.send([Message.user("hi")], [], "sys")
    assert len(fake.calls) == 1


def test_fakellm_continues_after_a_raised_exception() -> None:
    fake = FakeLLM([RuntimeError("boom"), final("recovered")])
    with pytest.raises(RuntimeError, match="boom"):
        fake.send([Message.user("one")], [], "sys")
    assert fake.send([Message.user("two")], [], "sys").text == "recovered"
    assert len(fake.calls) == 2


def test_tool_call_auto_ids_and_tool_calls_builder() -> None:
    r1 = tool_call("list_files", {})
    r2 = tool_call("read_file", {"path": "a.txt"})
    r3 = tool_call("read_file", {"path": "b.txt"}, id="custom_99")

    assert r1.tool_requests[0].id == "call_1"
    assert r2.tool_requests[0].id == "call_2"
    assert r3.tool_requests[0].id == "custom_99"

    multi = tool_calls(
        ToolRequest(id="a", name="t1", arguments={}),
        ToolRequest(id="b", name="t2", arguments={}),
        text="thinking",
    )
    assert multi.text == "thinking"
    assert len(multi.tool_requests) == 2


def test_assert_history_valid_accepts_valid_histories() -> None:
    # Final only
    assert_history_valid([Message.user("hi"), Message.assistant("hello")])

    # Single call
    req1 = ToolRequest(id="c1", name="list_files", arguments={})
    assert_history_valid(
        [
            Message.user("list"),
            Message.assistant("", tool_requests=(req1,)),
            Message.tool(ToolResult(tool_call_id="c1", content="a.txt")),
            Message.assistant("found a.txt"),
        ]
    )

    # Multi-call
    req2 = ToolRequest(id="c2", name="read_file", arguments={"path": "a.txt"})
    assert_history_valid(
        [
            Message.user("do both"),
            Message.assistant("", tool_requests=(req1, req2)),
            Message.tool(ToolResult(tool_call_id="c1", content="a.txt")),
            Message.tool(ToolResult(tool_call_id="c2", content="hello")),
            Message.assistant("done"),
        ]
    )


def test_assert_history_valid_rejects_unmatched_tool_result() -> None:
    with pytest.raises(AssertionError, match="ghost_1"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.tool(ToolResult(tool_call_id="ghost_1", content="x")),
            ]
        )


def test_assert_history_valid_rejects_missing_tool_result_before_next_message() -> None:
    req = ToolRequest(id="miss_1", name="list_files", arguments={})
    with pytest.raises(AssertionError, match="miss_1"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req,)),
                Message.user("next"),
            ]
        )


def test_assert_history_valid_rejects_missing_tool_result_at_end_of_history() -> None:
    # The US-2 scenario: the history simply stops after the assistant's tool request.
    req = ToolRequest(id="miss_2", name="list_files", arguments={})
    with pytest.raises(AssertionError, match=r"miss_2.*end of history"):
        assert_history_valid([Message.user("hi"), Message.assistant("", tool_requests=(req,))])


def test_assert_history_valid_rejects_assistant_message_between_request_and_result() -> None:
    req = ToolRequest(id="miss_3", name="list_files", arguments={})
    with pytest.raises(AssertionError, match=r"miss_3.*before assistant message"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req,)),
                Message.assistant("text instead of a result"),
                Message.tool(ToolResult(tool_call_id="miss_3", content="late")),
            ]
        )


def test_assert_history_valid_rejects_partial_results_at_end_of_history() -> None:
    r1 = ToolRequest(id="c1", name="t1", arguments={})
    r2 = ToolRequest(id="c2", name="t2", arguments={})
    with pytest.raises(AssertionError, match=r"c2.*end of history"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(r1, r2)),
                Message.tool(ToolResult(tool_call_id="c1", content="1")),
            ]
        )


def test_assert_history_valid_rejects_partial_results_before_next_message() -> None:
    r1 = ToolRequest(id="c1", name="t1", arguments={})
    r2 = ToolRequest(id="c2", name="t2", arguments={})
    with pytest.raises(AssertionError, match=r"c2.*before user message"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(r1, r2)),
                Message.tool(ToolResult(tool_call_id="c1", content="1")),
                Message.user("next"),
            ]
        )


def test_assert_history_valid_rejects_result_with_wrong_id_while_others_pending() -> None:
    req = ToolRequest(id="c1", name="t1", arguments={})
    with pytest.raises(AssertionError, match=r"'ghost'.*no earlier matching request"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(req,)),
                Message.tool(ToolResult(tool_call_id="ghost", content="x")),
            ]
        )


def test_assert_history_valid_rejects_tool_message_without_call_id() -> None:
    req = ToolRequest(id="c1", name="t1", arguments={})
    orphan = Message(role="tool", content="no id")
    with pytest.raises(AssertionError, match="missing tool_call_id"):
        assert_history_valid(
            [Message.user("hi"), Message.assistant("", tool_requests=(req,)), orphan]
        )


def test_assert_history_valid_rejects_out_of_order_results() -> None:
    r1 = ToolRequest(id="c1", name="t1", arguments={})
    r2 = ToolRequest(id="c2", name="t2", arguments={})
    with pytest.raises(AssertionError, match="out of order"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(r1, r2)),
                Message.tool(ToolResult(tool_call_id="c2", content="2")),
                Message.tool(ToolResult(tool_call_id="c1", content="1")),
            ]
        )


def test_assert_history_valid_rejects_duplicate_result_for_same_id() -> None:
    r1 = ToolRequest(id="c1", name="t1", arguments={})
    with pytest.raises(AssertionError, match="Duplicate tool result"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(r1,)),
                Message.tool(ToolResult(tool_call_id="c1", content="1")),
                Message.tool(ToolResult(tool_call_id="c1", content="1 again")),
            ]
        )


def test_assert_history_valid_rejects_tool_message_first() -> None:
    with pytest.raises(AssertionError, match="first"):
        assert_history_valid([Message.tool(ToolResult(tool_call_id="c1", content="1"))])


def test_assert_history_valid_rejects_duplicate_request_ids_in_one_turn() -> None:
    r1 = ToolRequest(id="dup", name="t1", arguments={})
    r2 = ToolRequest(id="dup", name="t2", arguments={})
    with pytest.raises(AssertionError, match="Duplicate tool request id"):
        assert_history_valid(
            [
                Message.user("hi"),
                Message.assistant("", tool_requests=(r1, r2)),
            ]
        )


def test_fakellm_remaining_tracks_unused_entries() -> None:
    fake = FakeLLM([RuntimeError("boom"), final("ok")])
    assert fake.remaining == 2

    with pytest.raises(RuntimeError, match="boom"):
        fake.send([Message.user("1")], [], "sys")
    assert fake.remaining == 1

    fake.send([Message.user("2")], [], "sys")
    assert fake.remaining == 0

    with pytest.raises(AssertionError, match="FakeLLM script exhausted"):
        fake.send([Message.user("3")], [], "sys")
    assert fake.remaining == 0


def test_run_scripted_reraises_exhausted_script_assertion(sandbox: Sandbox) -> None:
    with pytest.raises(AssertionError, match="FakeLLM script exhausted"):
        run_scripted(sandbox, [tool_call("list_files", {})], "List files")


def test_run_result_raise_if_error(sandbox: Sandbox) -> None:
    ok = run_scripted(sandbox, [final("done")], "Say done")
    ok.raise_if_error()

    failed = run_scripted(sandbox, [RuntimeError("boom")], "Say done")
    assert isinstance(failed.error, RuntimeError)
    with pytest.raises(RuntimeError, match="boom"):
        failed.raise_if_error()
