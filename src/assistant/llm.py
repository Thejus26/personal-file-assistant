"""Groq OpenAI-compatible HTTP LLM client behind the LLMClient protocol."""

from __future__ import annotations

import json
import logging
import math
import time
from collections.abc import Callable, Sequence
from typing import Protocol, cast

import httpx

from assistant.config import Settings
from assistant.errors import APIError, LLMError, LLMTimeoutError, RateLimitError
from assistant.models import LLMResponse, Message, ToolRequest, ToolSchema

logger = logging.getLogger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_BACKOFF_SECONDS = 10.0

_AUTH_FAILED_MESSAGE = "authentication failed"
_UNREACHABLE_MESSAGE = "could not reach the model API"
_MALFORMED_REPLY_MESSAGE = "malformed reply from the model API"
_EMPTY_REPLY_MESSAGE = "the model returned an empty reply"
_DUPLICATE_IDS_MESSAGE = "duplicate tool call ids"
_TIMEOUT_MESSAGE = "the model API request timed out"
_RATE_LIMIT_MESSAGE = "the model API rate limit was exceeded"


class LLMClient(Protocol):
    """Minimal protocol implemented by real and fake LLM clients."""

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        system: str,
    ) -> LLMResponse:
        """Send conversation messages and tool schemas and return the parsed reply."""
        ...


def _as_dict(value: object) -> dict[str, object] | None:
    """Return value as a string-keyed dict, or None when it is not an object."""
    if not isinstance(value, dict):
        return None
    if not all(isinstance(key, str) for key in value):
        return None
    return cast(dict[str, object], value)


def _build_payload(
    model_name: str,
    messages: Sequence[Message],
    tools: Sequence[ToolSchema],
    system: str,
) -> dict[str, object]:
    """Serialize shared models into a Groq Chat Completions JSON request body."""
    encoded_messages: list[dict[str, object]] = []
    if system:
        encoded_messages.append({"role": "system", "content": system})

    for msg in messages:
        if msg.role == "user":
            encoded_messages.append({"role": "user", "content": msg.content})
        elif msg.role == "assistant":
            if msg.tool_requests:
                encoded_calls: list[dict[str, object]] = [
                    {
                        "id": req.id,
                        "type": "function",
                        "function": {
                            "name": req.name,
                            "arguments": (
                                req.arguments
                                if isinstance(req.arguments, str)
                                else json.dumps(req.arguments)
                            ),
                        },
                    }
                    for req in msg.tool_requests
                ]
                encoded_messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content or None,
                        "tool_calls": encoded_calls,
                    }
                )
            else:
                encoded_messages.append({"role": "assistant", "content": msg.content})
        elif msg.role == "tool":
            if not msg.tool_call_id:
                raise ValueError("tool message requires a non-empty tool_call_id")
            encoded_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": msg.tool_call_id,
                    "content": msg.content,
                }
            )
        else:
            raise ValueError(f"Unsupported message role: {msg.role!r}")

    payload: dict[str, object] = {
        "model": model_name,
        "messages": encoded_messages,
    }
    if tools:
        payload["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]
        payload["tool_choice"] = "auto"
    return payload


def _reject_json_constant(name: str) -> object:
    """Refuse NaN/Infinity so they never round-trip into the next request as invalid JSON."""
    raise ValueError(f"unsupported JSON constant: {name}")


def _parse_tool_arguments(raw_args: str) -> dict[str, object] | str:
    """Parse tool-call JSON arguments; keep the raw string if invalid or not an object."""
    try:
        parsed: object = json.loads(raw_args, parse_constant=_reject_json_constant)
    except (ValueError, RecursionError):
        # RecursionError: deeply nested JSON from the model must not crash the loop.
        return raw_args
    parsed_dict = _as_dict(parsed)
    if parsed_dict is None:
        return raw_args
    return parsed_dict


def _parse_tool_call(item: object) -> ToolRequest:
    """Parse one provider tool_calls entry into a ToolRequest."""
    entry = _as_dict(item)
    if entry is None:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    call_id = entry.get("id")
    if not isinstance(call_id, str) or not call_id:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    function = _as_dict(entry.get("function"))
    if function is None:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    name = function.get("name")
    if not isinstance(name, str) or not name:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    raw_args = function.get("arguments")
    if not isinstance(raw_args, str):
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    return ToolRequest(id=call_id, name=name, arguments=_parse_tool_arguments(raw_args))


def _parse_response(raw_body: bytes) -> LLMResponse:
    """Parse a bounded Chat Completions JSON response body into an LLMResponse."""
    decoded: object = None
    parsed_ok = False
    try:
        decoded = json.loads(raw_body)
        parsed_ok = True
    except (UnicodeDecodeError, ValueError, RecursionError):
        pass
    if not parsed_ok:
        # Raised outside the except block so no JSONDecodeError (which holds the body) is chained.
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    root = _as_dict(decoded)
    if root is None:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    choices = root.get("choices")
    if not isinstance(choices, list) or not choices:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    first_choice = _as_dict(choices[0])
    if first_choice is None:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    message = _as_dict(first_choice.get("message"))
    if message is None:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    raw_content = message.get("content")
    if raw_content is None:
        text = ""
    elif isinstance(raw_content, str):
        text = raw_content
    else:
        raise APIError(_MALFORMED_REPLY_MESSAGE)

    raw_tool_calls = message.get("tool_calls")
    parsed_requests: list[ToolRequest] = []
    if raw_tool_calls is not None:
        if not isinstance(raw_tool_calls, list):
            raise APIError(_MALFORMED_REPLY_MESSAGE)
        seen_ids: set[str] = set()
        for item in raw_tool_calls:
            req = _parse_tool_call(item)
            if req.id in seen_ids:
                raise APIError(_DUPLICATE_IDS_MESSAGE)
            seen_ids.add(req.id)
            parsed_requests.append(req)

    if not text.strip() and not parsed_requests:
        raise APIError(_EMPTY_REPLY_MESSAGE)

    return LLMResponse(text=text, tool_requests=tuple(parsed_requests))


def _read_bounded_body(response: httpx.Response, max_bytes: int = MAX_RESPONSE_BYTES) -> bytes:
    """Read response bytes up to max_bytes, rejecting oversized bodies before parsing."""
    content_length = response.headers.get("Content-Length")
    if content_length is not None:
        try:
            declared = int(content_length.strip())
        except ValueError:
            declared = -1
        if declared > max_bytes:
            raise APIError(_MALFORMED_REPLY_MESSAGE)

    chunks: list[bytes] = []
    total = 0
    for chunk in response.iter_bytes():
        total += len(chunk)
        if total > max_bytes:
            raise APIError(_MALFORMED_REPLY_MESSAGE)
        chunks.append(chunk)
    return b"".join(chunks)


def _compute_retry_delay(retry_number: int, retry_after_header: str | None) -> float:
    """Compute retry wait seconds: numeric Retry-After or exponential backoff, capped at 10 s."""
    if retry_after_header is not None:
        try:
            parsed = float(retry_after_header.strip())
        except ValueError:
            parsed = -1.0
        if math.isfinite(parsed) and parsed >= 0.0:
            return min(parsed, MAX_BACKOFF_SECONDS)
    return min(float(2 ** (retry_number - 1)), MAX_BACKOFF_SECONDS)


def _map_http_error(status: int) -> tuple[LLMError, bool]:
    """Map a non-2xx HTTP status code to (exception, retryable)."""
    if status == 429:
        return (RateLimitError(_RATE_LIMIT_MESSAGE), True)
    if status in (401, 403):
        return (APIError(_AUTH_FAILED_MESSAGE), False)
    if 500 <= status < 600:
        return (APIError(f"the model API returned HTTP {status}"), True)
    return (APIError(f"the model API returned HTTP {status}"), False)


class GroqLLMClient:
    """Direct httpx client for Groq's OpenAI-compatible Chat Completions endpoint."""

    def __init__(
        self,
        settings: Settings,
        http_client: httpx.Client | None = None,
        *,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api_key = settings.llm_api_key
        self._model_name = settings.model_name
        self._timeout = httpx.Timeout(settings.llm_timeout_seconds)
        self._max_retries = settings.llm_max_retries
        self._sleep = sleep
        self._owns_client = http_client is None
        self._http_client = (
            http_client if http_client is not None else httpx.Client(timeout=self._timeout)
        )

    def close(self) -> None:
        """Close the underlying httpx.Client if this instance created it."""
        if self._owns_client:
            self._http_client.close()

    def send(
        self,
        messages: Sequence[Message],
        tools: Sequence[ToolSchema],
        system: str,
    ) -> LLMResponse:
        """Send a Chat Completions request with bounded retries and safe error mapping."""
        payload = _build_payload(self._model_name, messages, tools, system)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        max_attempts = self._max_retries + 1

        for attempt in range(1, max_attempts + 1):
            start = time.monotonic()
            error: LLMError | None = None
            retryable = False
            retry_after: str | None = None
            outcome = "unknown"

            try:
                with self._http_client.stream(
                    "POST",
                    GROQ_CHAT_COMPLETIONS_URL,
                    headers=headers,
                    json=payload,
                    timeout=self._timeout,
                ) as response:
                    status = response.status_code
                    outcome = f"HTTP {status}"
                    if 200 <= status < 300:
                        try:
                            raw_body = _read_bounded_body(response)
                        except APIError as read_error:
                            error = read_error
                            retryable = False
                        else:
                            duration_ms = (time.monotonic() - start) * 1000.0
                            logger.debug(
                                "LLM attempt %d/%d completed (%s, %.1f ms)",
                                attempt,
                                max_attempts,
                                outcome,
                                duration_ms,
                            )
                            return _parse_response(raw_body)
                    else:
                        error, retryable = _map_http_error(status)
                        if retryable:
                            retry_after = response.headers.get("Retry-After")
            except httpx.TimeoutException as exc:
                error = LLMTimeoutError(_TIMEOUT_MESSAGE)
                retryable = True
                outcome = type(exc).__name__
            except httpx.DecodingError as exc:
                # A 2xx body with a bad Content-Encoding is a bad reply, not a network failure.
                error = APIError(_MALFORMED_REPLY_MESSAGE)
                retryable = False
                outcome = type(exc).__name__
            except httpx.TransportError as exc:
                error = APIError(_UNREACHABLE_MESSAGE)
                retryable = False
                outcome = type(exc).__name__

            duration_ms = (time.monotonic() - start) * 1000.0
            logger.debug(
                "LLM attempt %d/%d failed (%s, %.1f ms)",
                attempt,
                max_attempts,
                outcome,
                duration_ms,
            )

            if error is None:  # pragma: no cover - defensive; every non-return path sets error
                raise APIError(_MALFORMED_REPLY_MESSAGE)
            if not retryable or attempt == max_attempts:
                raise error

            delay = _compute_retry_delay(attempt, retry_after)
            logger.warning(
                "LLM request failed (%s); retrying in %.1f s (retry %d/%d)",
                outcome,
                delay,
                attempt,
                self._max_retries,
            )
            self._sleep(delay)

        raise AssertionError("unreachable")  # pragma: no cover


def build_llm_client(
    settings: Settings,
    http_client: httpx.Client | None = None,
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> LLMClient:
    """Build the configured Groq LLMClient."""
    return GroqLLMClient(settings, http_client=http_client, sleep=sleep)
