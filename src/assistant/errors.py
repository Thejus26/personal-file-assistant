"""Typed exception hierarchy for the personal file assistant."""


class AssistantError(Exception):
    """Base exception for all assistant errors."""


class ToolError(AssistantError):
    """Base exception for errors during tool lookup, validation, or execution."""


class UnknownToolError(ToolError):
    """Raised when the model requests a tool that is not registered."""


class InvalidArgumentsError(ToolError):
    """Raised when tool arguments fail schema or type validation."""


class ToolExecutionError(ToolError):
    """Raised when a tool fails while executing."""


class SandboxError(ToolError):
    """Raised when a requested path violates sandbox containment rules."""


class LLMError(AssistantError):
    """Base exception for errors communicating with the LLM provider."""


class APIError(LLMError):
    """Raised when the LLM API returns an unexpected error response."""


class RateLimitError(LLMError):
    """Raised when the LLM API rate limit is exceeded."""


class LLMTimeoutError(LLMError):
    """Raised when an LLM API request times out."""


class MaxIterationsError(AssistantError):
    """Raised when the agent loop exceeds its maximum iteration limit."""

    iterations: int

    def __init__(self, iterations: int) -> None:
        super().__init__(f"Agent loop exceeded maximum iterations ({iterations}).")
        self.iterations = iterations

    def __reduce__(self) -> tuple[type["MaxIterationsError"], tuple[int]]:
        """Rebuild from `iterations` so copy and pickle keep the integer attribute."""
        return (type(self), (self.iterations,))


class ConfigError(AssistantError):
    """Raised when configuration loading or validation fails."""
