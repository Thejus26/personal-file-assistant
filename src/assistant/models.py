"""Immutable shared data types passed between agent layers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolRequest:
    """A single tool invocation requested by the model."""

    id: str
    name: str
    arguments: dict[str, Any] | str

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("id must not be empty")


@dataclass(frozen=True)
class ToolResult:
    """The outcome of executing a requested tool."""

    tool_call_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ToolSchema:
    """JSON-schema description of a tool exposed to the model."""

    name: str
    description: str
    parameters: dict[str, Any]

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("name must not be empty")


@dataclass(frozen=True)
class Message:
    """A single message in the conversation history."""

    role: Role
    content: str
    tool_requests: tuple[ToolRequest, ...] = ()
    tool_call_id: str | None = None

    @classmethod
    def user(cls, text: str) -> Message:
        """Create a user message; rejects empty content."""
        if not text:
            raise ValueError("content must not be empty")
        return cls(role="user", content=text)

    @classmethod
    def assistant(
        cls,
        text: str,
        tool_requests: tuple[ToolRequest, ...] = (),
    ) -> Message:
        """Create an assistant message; empty text is allowed only with tool_requests."""
        if not text and not tool_requests:
            raise ValueError("content must not be empty without tool_requests")
        return cls(role="assistant", content=text, tool_requests=tool_requests)

    @classmethod
    def tool(cls, result: ToolResult) -> Message:
        """Create a tool-result message from a ToolResult."""
        return cls(
            role="tool",
            content=result.content,
            tool_call_id=result.tool_call_id,
        )


@dataclass(frozen=True)
class LLMResponse:
    """A single response from the LLM client."""

    text: str
    tool_requests: tuple[ToolRequest, ...] = ()

    @property
    def is_final(self) -> bool:
        """Return True when the model produced no tool requests."""
        return not self.tool_requests
