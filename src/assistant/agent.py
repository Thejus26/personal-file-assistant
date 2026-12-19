"""Core tool-calling agent loop."""

from __future__ import annotations

import logging
import time

from assistant.errors import LLMError, MaxIterationsError, SandboxError, ToolError
from assistant.llm import LLMClient
from assistant.logtext import safe_log_text
from assistant.models import Message, ToolRequest, ToolResult
from assistant.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# Intentionally duplicated from tools/_text.py (TRUNCATION_MARKER_TEMPLATE):
# agent.py must not import tool helper modules.
_TRUNCATION_MARKER = "\n... [truncated, {n} more characters]"
_LOG_VALUE_CHARS = 60
_LOG_ARGS_CHARS = 160


def _truncate(text: str, max_chars: int) -> str:
    """Truncate text to max_chars and append a visible marker when over the limit."""
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}{_TRUNCATION_MARKER.format(n=len(text) - max_chars)}"


def _log_name(name: object) -> str:
    """Return a tool name as one log token the model cannot use to forge other fields.

    The name is model-supplied. Anything that could be read as a field boundary (a space, comma,
    quote or equals sign) or that is empty gets single-quoted, as the spec 17 grammar requires.
    """
    text = safe_log_text(name, _LOG_VALUE_CHARS)
    if not text or any(ch in text for ch in " ,'=\""):
        return f"'{text}'"
    return text


def _summarize_args(arguments: object) -> str:
    """Build a bounded, single-line argument summary without exposing non-string values."""
    if not isinstance(arguments, dict):
        return "<invalid>"
    if not arguments:
        return "none"
    parts: list[str] = []
    total_len = 0
    for key, value in arguments.items():
        safe_key = safe_log_text(key, _LOG_VALUE_CHARS)
        if isinstance(value, str):
            part = f"{safe_key}='{safe_log_text(value, _LOG_VALUE_CHARS)}'"
        else:
            part = f"{safe_key}={type(value).__name__}"
        parts.append(part)
        total_len += len(part) + (1 if len(parts) > 1 else 0)
        if total_len > _LOG_ARGS_CHARS:
            break
    summary = " ".join(parts)
    if len(summary) <= _LOG_ARGS_CHARS:
        return summary
    return f"{summary[: _LOG_ARGS_CHARS - 3]}..."


class Agent:
    """Runs a bounded LLM tool-calling loop over an in-process message history."""

    def __init__(
        self,
        llm: LLMClient,
        registry: ToolRegistry,
        *,
        system_prompt: str,
        max_iterations: int,
        max_observation_chars: int,
    ) -> None:
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")
        if max_observation_chars < 1:
            raise ValueError("max_observation_chars must be at least 1")
        if not system_prompt.strip():
            raise ValueError("system_prompt must not be empty")

        self._llm = llm
        self._registry = registry
        self._system_prompt = system_prompt
        self._max_iterations = max_iterations
        self._max_observation_chars = max_observation_chars
        self._history: list[Message] = []

    @property
    def history(self) -> tuple[Message, ...]:
        """Return an immutable snapshot of the conversation history."""
        return tuple(self._history)

    def reset(self) -> None:
        """Clear the in-process conversation history."""
        self._history.clear()

    def _dispatch(self, request: ToolRequest) -> ToolResult:
        """Execute one tool request, map ToolError to an error observation, and truncate."""
        # Durations use perf_counter() in whole ms. Log only on ToolError/success (no finally)
        # so logging can never mask an unexpected exception.
        start = time.perf_counter()
        try:
            content = self._registry.execute(request.name, request.arguments)
            duration_ms = int((time.perf_counter() - start) * 1000)
            is_error = False
        except ToolError as exc:
            duration_ms = int((time.perf_counter() - start) * 1000)
            tool_name = _log_name(request.name)
            event = "refused_path" if isinstance(exc, SandboxError) else "tool_call"
            logger.warning(
                "%s name=%s args=%s duration_ms=%d ok=false error_type=%s",
                event,
                tool_name,
                _summarize_args(request.arguments),
                duration_ms,
                type(exc).__name__,
            )
            content = f"Error: {exc}"
            is_error = True
        else:
            tool_name = _log_name(request.name)
            # result_chars is the raw length before truncation so it pairs with removed_chars.
            logger.info(
                "tool_call name=%s args=%s duration_ms=%d ok=true result_chars=%d",
                tool_name,
                _summarize_args(request.arguments),
                duration_ms,
                len(content),
            )

        removed_chars = len(content) - self._max_observation_chars
        if removed_chars > 0:
            logger.warning(
                "observation_truncated name=%s removed_chars=%d",
                tool_name,
                removed_chars,
            )
        return ToolResult(
            tool_call_id=request.id,
            content=_truncate(content, self._max_observation_chars),
            is_error=is_error,
        )

    def run(self, user_input: str) -> str:
        """Send user input through the tool-calling loop and return the final answer."""
        if not user_input.strip():
            raise ValueError("user_input must not be empty")

        saved_len = len(self._history)
        self._history.append(Message.user(user_input))

        for step in range(1, self._max_iterations + 1):
            try:
                try:
                    response = self._llm.send(
                        self.history,
                        self._registry.schemas(),
                        self._system_prompt,
                    )
                except LLMError as exc:
                    # Log only the class name; the message may carry provider details.
                    logger.error("llm_error type=%s", type(exc).__name__)
                    raise

                requested = (
                    ",".join(_log_name(req.name) for req in response.tool_requests)
                    if response.tool_requests
                    else "none"
                )
                logger.info("step=%d requested_tools=%s", step, requested)

                if response.is_final:
                    self._history.append(Message.assistant(response.text))
                    return response.text

                self._history.append(Message.assistant(response.text, response.tool_requests))

                for request in response.tool_requests:
                    result = self._dispatch(request)
                    self._history.append(Message.tool(result))
            except BaseException:
                # A failed run() must not leave a half-finished turn behind (for example an
                # assistant message whose tool requests have no results), so the next call
                # starts from a valid history. BaseException also covers KeyboardInterrupt.
                del self._history[saved_len:]
                raise

        # Outside the try block so history stays intact with every tool request answered.
        logger.warning("max_iterations_reached iterations=%d", self._max_iterations)
        raise MaxIterationsError(self._max_iterations)
