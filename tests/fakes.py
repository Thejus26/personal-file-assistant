"""Offline test fakes and history validator for the agent."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from assistant.agent import SYSTEM_PROMPT, Agent
from assistant.config import (
    DEFAULT_LLM_MAX_RETRIES,
    DEFAULT_LLM_TIMEOUT_SECONDS,
    DEFAULT_MAX_FILE_CHARS,
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_MAX_LIST_ENTRIES,
    DEFAULT_MAX_OBSERVATION_CHARS,
    DEFAULT_MAX_READ_BYTES,
    Settings,
)
from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema
from assistant.tools import ConfirmRename, build_default_registry

if TYPE_CHECKING:
    from tests.conftest import Sandbox

_call_counter: int = 0


def reset_call_counter() -> None:
    """Reset the auto-generated tool call id counter."""
    global _call_counter
    _call_counter = 0


class FakeLLM:
    """Scripted LLM client that records every call and returns or raises in order."""

    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None:
        self._script: list[LLMResponse | Exception] = list(script)
        self._index: int = 0
        self.calls: list[tuple[tuple[Message, ...], tuple[ToolSchema, ...], str]] = []

    @property
    def remaining(self) -> int:
        """Return the number of unused entries left in the script."""
        return len(self._script) - self._index

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        system: str,
    ) -> LLMResponse:
        """Record the call and return the next scripted response or raise."""
        self.calls.append((tuple(messages), tuple(tools), system))
        if self._index >= len(self._script):
            raise AssertionError("FakeLLM script exhausted")
        item = self._script[self._index]
        self._index += 1
        if isinstance(item, Exception):
            raise item
        return item


def final(text: str) -> LLMResponse:
    """Build a final (no tool requests) LLMResponse."""
    return LLMResponse(text=text)


def tool_call(
    name: str,
    arguments: dict[str, Any] | str,
    id: str | None = None,
) -> LLMResponse:
    """Build an LLMResponse with a single ToolRequest and an auto-generated id if omitted."""
    global _call_counter
    if id is None:
        _call_counter += 1
        call_id = f"call_{_call_counter}"
    else:
        call_id = id
    return LLMResponse(
        text="",
        tool_requests=(ToolRequest(id=call_id, name=name, arguments=arguments),),
    )


def tool_calls(*requests: ToolRequest, text: str = "") -> LLMResponse:
    """Build an LLMResponse with multiple ToolRequests in one turn."""
    return LLMResponse(text=text, tool_requests=tuple(requests))


def assert_history_valid(messages: Sequence[Message]) -> None:
    """Assert that every tool request has a matching tool result in order."""
    pending_ids: list[str] = []
    seen_result_ids: set[str] = set()

    for idx, msg in enumerate(messages):
        if msg.role == "tool":
            if idx == 0:
                raise AssertionError("Tool message cannot appear first in history")
            if msg.tool_call_id is None:
                raise AssertionError("Tool message is missing tool_call_id")
            if msg.tool_call_id in seen_result_ids:
                raise AssertionError(f"Duplicate tool result for id {msg.tool_call_id!r}")
            if not pending_ids:
                raise AssertionError(
                    f"Tool result for id {msg.tool_call_id!r} has no earlier matching request"
                )
            expected_id = pending_ids[0]
            if msg.tool_call_id != expected_id:
                if msg.tool_call_id in pending_ids:
                    raise AssertionError(
                        f"Tool results out of order: expected {expected_id!r}, "
                        f"got {msg.tool_call_id!r}"
                    )
                raise AssertionError(
                    f"Tool result for id {msg.tool_call_id!r} has no earlier matching request"
                )
            pending_ids.pop(0)
            seen_result_ids.add(msg.tool_call_id)
        else:
            if pending_ids:
                raise AssertionError(
                    f"Missing tool result for request id {pending_ids[0]!r} "
                    f"before {msg.role} message"
                )
            if msg.role == "assistant" and msg.tool_requests:
                turn_ids: set[str] = set()
                for req in msg.tool_requests:
                    if req.id in turn_ids:
                        raise AssertionError(
                            f"Duplicate tool request id {req.id!r} in a single turn"
                        )
                    turn_ids.add(req.id)
                    pending_ids.append(req.id)

    if pending_ids:
        raise AssertionError(
            f"Missing tool result for request id {pending_ids[0]!r} at end of history"
        )


@dataclass(frozen=True)
class RunResult:
    """Outcome of running a scripted request through the real Agent and default registry."""

    answer: str | None
    history: tuple[Message, ...]
    calls: list[tuple[tuple[Message, ...], tuple[ToolSchema, ...], str]]
    error: Exception | None
    remaining: int

    def raise_if_error(self) -> None:
        """Re-raise the stored exception so a failing flow shows its real traceback."""
        if self.error is not None:
            raise self.error


def run_scripted(
    sandbox: Sandbox,
    script: Sequence[LLMResponse | Exception],
    request: str,
    confirm: ConfirmRename | None = None,
    settings_overrides: dict[str, int] | None = None,
) -> RunResult:
    """Run one request through the real Agent and default registry with a FakeLLM."""
    # Build Settings directly from config defaults so .env is never read and Flow 4 can set
    # max_observation_chars below max_file_chars (which load_settings rejects).
    settings = Settings(
        llm_api_key="test-key",
        model_name="test-model",
        sandbox_root=sandbox.root,
        max_iterations=DEFAULT_MAX_ITERATIONS,
        max_read_bytes=DEFAULT_MAX_READ_BYTES,
        max_file_chars=DEFAULT_MAX_FILE_CHARS,
        max_observation_chars=DEFAULT_MAX_OBSERVATION_CHARS,
        max_list_entries=DEFAULT_MAX_LIST_ENTRIES,
        llm_timeout_seconds=DEFAULT_LLM_TIMEOUT_SECONDS,
        llm_max_retries=DEFAULT_LLM_MAX_RETRIES,
    )
    if settings_overrides:
        settings = replace(settings, **settings_overrides)

    fake = FakeLLM(script)
    registry = build_default_registry(settings, confirm_rename=confirm)
    agent = Agent(
        fake,
        registry,
        system_prompt=SYSTEM_PROMPT,
        max_iterations=settings.max_iterations,
        max_observation_chars=settings.max_observation_chars,
    )

    answer: str | None = None
    error: Exception | None = None
    try:
        answer = agent.run(request)
    except AssertionError:
        # Let FakeLLM's exhausted-script AssertionError fail the test loudly.
        raise
    except Exception as exc:
        error = exc

    return RunResult(
        answer=answer,
        history=agent.history,
        calls=fake.calls,
        error=error,
        remaining=fake.remaining,
    )
