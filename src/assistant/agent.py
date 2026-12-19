"""Core tool-calling agent loop."""

from __future__ import annotations

from assistant.errors import MaxIterationsError, ToolError
from assistant.llm import LLMClient
from assistant.models import Message, ToolRequest, ToolResult
from assistant.tools.registry import ToolRegistry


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
        # Stored for spec 16 (bounded observations); not yet applied here.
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
        """Execute one tool request and convert ToolError into an error observation."""
        try:
            content = self._registry.execute(request.name, request.arguments)
        except ToolError as exc:
            return ToolResult(
                tool_call_id=request.id,
                content=f"Error: {exc}",
                is_error=True,
            )
        return ToolResult(tool_call_id=request.id, content=content)

    def run(self, user_input: str) -> str:
        """Send user input through the tool-calling loop and return the final answer."""
        if not user_input.strip():
            raise ValueError("user_input must not be empty")

        saved_len = len(self._history)
        self._history.append(Message.user(user_input))

        for _ in range(self._max_iterations):
            # Hook point (spec 17): structured per-iteration logging.
            try:
                response = self._llm.send(
                    self.history,
                    self._registry.schemas(),
                    self._system_prompt,
                )

                if response.is_final:
                    self._history.append(Message.assistant(response.text))
                    return response.text

                self._history.append(Message.assistant(response.text, response.tool_requests))

                for request in response.tool_requests:
                    result = self._dispatch(request)
                    # Hook point (spec 16): truncate content to self._max_observation_chars.
                    self._history.append(Message.tool(result))
            except BaseException:
                # A failed run() must not leave a half-finished turn behind (for example an
                # assistant message whose tool requests have no results), so the next call
                # starts from a valid history. BaseException also covers KeyboardInterrupt.
                del self._history[saved_len:]
                raise

        # Outside the try block so history stays intact with every tool request answered.
        raise MaxIterationsError(self._max_iterations)
