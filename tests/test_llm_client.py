"""Offline unit tests for the Groq LLM client using httpx.MockTransport."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from assistant.config import Settings
from assistant.errors import APIError, LLMError, LLMTimeoutError, RateLimitError
from assistant.llm import (
    GROQ_CHAT_COMPLETIONS_URL,
    MAX_RESPONSE_BYTES,
    GroqLLMClient,
    LLMClient,
    _compute_retry_delay,
    build_llm_client,
)
from assistant.models import Message, ToolRequest, ToolResult, ToolSchema
from tests.fakes import FakeLLM, final

FAKE_KEY = "test-key"
MODEL_NAME = "openai/gpt-oss-120b"


def _settings(
    tmp_path: Path,
    *,
    timeout_seconds: float = 30.0,
    max_retries: int = 2,
) -> Settings:
    return Settings(
        llm_api_key=FAKE_KEY,
        model_name=MODEL_NAME,
        sandbox_root=tmp_path,
        max_iterations=10,
        max_read_bytes=200_000,
        max_file_chars=6_000,
        max_observation_chars=8_000,
        max_list_entries=200,
        llm_timeout_seconds=timeout_seconds,
        llm_max_retries=max_retries,
    )


def _reply(
    *,
    content: Any = "hello",
    tool_calls: Any = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    if extra:
        message.update(extra)
    return {"choices": [{"message": message}]}


def _make_client(
    tmp_path: Path,
    handler: Any,
    *,
    max_retries: int = 2,
    sleeps: list[float] | None = None,
) -> GroqLLMClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    recorded = sleeps if sleeps is not None else []
    return GroqLLMClient(
        _settings(tmp_path, max_retries=max_retries),
        http_client=http_client,
        sleep=recorded.append,
    )


def _read_tool_schema() -> ToolSchema:
    return ToolSchema(
        name="read_file",
        description="Read a text file in the sandbox.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    )


def test_fake_llm_satisfies_protocol() -> None:
    """FakeLLM is assignable to LLMClient (checked by mypy --strict)."""
    client: LLMClient = FakeLLM([final("ok")])
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "ok"


def test_build_llm_client_returns_working_client(tmp_path: Path) -> None:
    """build_llm_client wires an injected httpx.Client cleanly."""
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=_reply(content="done"))
    )
    http_client = httpx.Client(transport=transport)
    client = build_llm_client(_settings(tmp_path), http_client=http_client)
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "done"
    assert response.is_final


def test_request_format_headers_and_history(tmp_path: Path) -> None:
    """Request builder emits endpoint, bearer key, system, messages, and tools."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_reply(content="all set"))

    client = _make_client(tmp_path, handler)
    messages = [
        Message.user("summarize notes.txt"),
        Message.assistant(
            "",
            tool_requests=(
                ToolRequest(id="call_1", name="read_file", arguments={"path": "notes.txt"}),
                ToolRequest(id="call_2", name="read_file", arguments="{bad json"),
            ),
        ),
        Message.tool(ToolResult(tool_call_id="call_1", content="file contents")),
        Message.tool(ToolResult(tool_call_id="call_2", content="invalid args", is_error=True)),
    ]
    response = client.send(messages, [_read_tool_schema()], "You are careful.")

    assert response.text == "all set"
    assert len(captured) == 1
    req = captured[0]
    assert str(req.url) == GROQ_CHAT_COMPLETIONS_URL
    assert req.method == "POST"
    assert req.headers["Authorization"] == f"Bearer {FAKE_KEY}"
    assert req.headers["Content-Type"] == "application/json"

    body = json.loads(req.content)
    assert body["model"] == MODEL_NAME
    assert body["tool_choice"] == "auto"
    assert body["tools"][0] == {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file in the sandbox.",
            "parameters": _read_tool_schema().parameters,
        },
    }
    assert body["messages"] == [
        {"role": "system", "content": "You are careful."},
        {"role": "user", "content": "summarize notes.txt"},
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": '{"path": "notes.txt"}'},
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {"name": "read_file", "arguments": "{bad json"},
                },
            ],
        },
        {"role": "tool", "tool_call_id": "call_1", "content": "file contents"},
        {"role": "tool", "tool_call_id": "call_2", "content": "invalid args"},
    ]


def test_text_only_reply_ignores_extra_provider_fields(tmp_path: Path) -> None:
    """US-1: text-only reply returns LLMResponse with empty tool_requests."""
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(
            200,
            json=_reply(content="Here is the summary.", extra={"reasoning": "thinking"}),
        ),
    )
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "Here is the summary."
    assert response.tool_requests == ()
    assert response.is_final


def test_single_tool_request_reply(tmp_path: Path) -> None:
    """US-2: tool request JSON string arguments are parsed into a dict."""
    tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path": "notes.txt"}'},
        }
    ]
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=None, tool_calls=tool_calls)),
    )
    response = client.send([Message.user("read it")], [_read_tool_schema()], "sys")
    assert response.text == ""
    assert not response.is_final
    assert response.tool_requests == (
        ToolRequest(id="call_1", name="read_file", arguments={"path": "notes.txt"}),
    )


def test_multiple_tool_requests_and_text_preserved(tmp_path: Path) -> None:
    """Text and multiple tool requests in one reply are all preserved."""
    tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "list_files", "arguments": "{}"},
        },
        {
            "id": "call_2",
            "type": "function",
            "function": {"name": "read_file", "arguments": '{"path": "a.txt"}'},
        },
    ]
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(
            200,
            json=_reply(content="Checking files.", tool_calls=tool_calls),
        ),
    )
    response = client.send([Message.user("check")], [_read_tool_schema()], "sys")
    assert response.text == "Checking files."
    assert len(response.tool_requests) == 2
    assert response.tool_requests[0].id == "call_1"
    assert response.tool_requests[1].id == "call_2"


@pytest.mark.parametrize("raw_args", ["{not valid json", '["a", "b"]', "42"])
def test_non_object_or_invalid_json_arguments_kept_raw(tmp_path: Path, raw_args: str) -> None:
    """Invalid JSON or non-object JSON tool arguments remain raw strings."""
    tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "read_file", "arguments": raw_args},
        }
    ]
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=None, tool_calls=tool_calls)),
    )
    response = client.send([Message.user("read")], [_read_tool_schema()], "sys")
    assert response.tool_requests[0].arguments == raw_args


@pytest.mark.parametrize("content", [None, "", "   "])
def test_empty_reply_raises_api_error(tmp_path: Path, content: str | None) -> None:
    """Reply with neither text nor tool requests raises APIError."""
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=content)),
    )
    with pytest.raises(APIError, match="^the model returned an empty reply$"):
        client.send([Message.user("hi")], [], "sys")


def test_duplicate_tool_call_ids_raise_api_error(tmp_path: Path) -> None:
    """Duplicate tool-call ids in one reply raise APIError."""
    tool_calls = [
        {"id": "dup", "type": "function", "function": {"name": "list_files", "arguments": "{}"}},
        {"id": "dup", "type": "function", "function": {"name": "read_file", "arguments": "{}"}},
    ]
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=None, tool_calls=tool_calls)),
    )
    with pytest.raises(APIError, match="^duplicate tool call ids$"):
        client.send([Message.user("hi")], [], "sys")


@pytest.mark.parametrize("status", [401, 403])
def test_auth_errors_not_retried_and_hide_secrets(tmp_path: Path, status: int) -> None:
    """US-4: 401/403 raise authentication failed with no key or body text."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(status, text=f"Invalid key {FAKE_KEY}")

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    with pytest.raises(APIError, match="^authentication failed$") as exc_info:
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 1
    assert sleeps == []
    assert FAKE_KEY not in str(exc_info.value)


def test_other_4xx_not_retried_status_only(tmp_path: Path) -> None:
    """400 Bad Request is not retried and omits the response body."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(400, json={"error": {"message": f"secret {FAKE_KEY}"}})

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    with pytest.raises(APIError, match="^the model API returned HTTP 400$"):
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 1
    assert sleeps == []


def test_429_then_success_honors_retry_after(tmp_path: Path) -> None:
    """US-3: 429 with Retry-After: 2 sleeps 2 seconds and succeeds."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json=_reply(content="recovered"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "recovered"
    assert attempts == 2
    assert sleeps == [2.0]


def test_retry_after_capped_at_ten_seconds(tmp_path: Path) -> None:
    """Retry-After: 600 is capped at 10 seconds."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "600"})
        return httpx.Response(200, json=_reply(content="ok"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    client.send([Message.user("hi")], [], "sys")
    assert sleeps == [10.0]


def test_retry_after_http_date_ignored(tmp_path: Path) -> None:
    """HTTP-date Retry-After is ignored in favor of default backoff."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})
        return httpx.Response(200, json=_reply(content="ok"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    client.send([Message.user("hi")], [], "sys")
    assert sleeps == [1.0]


def test_500_then_success(tmp_path: Path) -> None:
    """HTTP 500 is retried with exponential backoff and can recover."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(500, text="boom")
        return httpx.Response(200, json=_reply(content="ok"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "ok"
    assert attempts == 2
    assert sleeps == [1.0]


def test_timeout_then_success(tmp_path: Path) -> None:
    """TimeoutException is retried and can recover."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout(f"timeout with {FAKE_KEY}")
        return httpx.Response(200, json=_reply(content="ok"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    response = client.send([Message.user("hi")], [], "sys")
    assert response.text == "ok"
    assert attempts == 2
    assert sleeps == [1.0]


def test_transport_error_not_retried(tmp_path: Path) -> None:
    """Non-timeout transport errors map to APIError without retrying."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ConnectError(f"dns fail {FAKE_KEY}")

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    with pytest.raises(APIError, match="^could not reach the model API$") as exc_info:
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 1
    assert sleeps == []
    assert FAKE_KEY not in str(exc_info.value)


def test_retries_exhausted_raises_last_mapped_error(tmp_path: Path) -> None:
    """After llm_max_retries + 1 attempts, the last mapped error is raised."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(429)

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, max_retries=2, sleeps=sleeps)
    with pytest.raises(RateLimitError) as exc_info:
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 3
    assert sleeps == [1.0, 2.0]
    assert FAKE_KEY not in str(exc_info.value)


def test_timeout_retries_exhausted(tmp_path: Path) -> None:
    """Repeated timeouts raise LLMTimeoutError after llm_max_retries + 1 attempts."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("slow")

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, max_retries=2, sleeps=sleeps)
    with pytest.raises(LLMTimeoutError):
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 3
    assert sleeps == [1.0, 2.0]


def test_default_backoff_sequence() -> None:
    """Default backoff follows min(2 ** (n - 1), 10)."""
    assert [_compute_retry_delay(n, None) for n in range(1, 7)] == [
        1.0,
        2.0,
        4.0,
        8.0,
        10.0,
        10.0,
    ]


@pytest.mark.parametrize(
    "raw_body",
    [
        b"not json",
        b"[]",
        b"{}",
        b'{"choices": []}',
        b'{"choices": [{}]}',
        b'{"choices": [{"message": {"content": 123}}]}',
        b'{"choices": [{"message": {"content": null, "tool_calls": "bad"}}]}',
        b'{"choices": [{"message": {"content": null, "tool_calls": [{"id": "1"}]}}]}',
        (
            b'{"choices": [{"message": {"content": null, '
            b'"tool_calls": [{"id": "1", "function": {"name": "read_file"}}]}}]}'
        ),
    ],
)
def test_malformed_body_and_missing_fields(tmp_path: Path, raw_body: bytes) -> None:
    """Malformed JSON or missing expected fields raise APIError."""
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, content=raw_body),
    )
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


def _valid_body() -> bytes:
    """A reply that parses successfully, so only the size check can reject it."""
    return json.dumps(_reply(content="fine")).encode()


def test_oversized_streamed_body_rejected_before_parsing(tmp_path: Path) -> None:
    """A valid reply padded past 5 MB (no Content-Length) is rejected while streaming."""
    chunk = b" " * 65_536
    padding_chunks = MAX_RESPONSE_BYTES // len(chunk) + 1

    def body() -> Iterator[bytes]:
        yield _valid_body()
        for _ in range(padding_chunks):
            yield chunk

    client = _make_client(tmp_path, lambda request: httpx.Response(200, content=body()))
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


def test_oversized_buffered_body_rejected_before_parsing(tmp_path: Path) -> None:
    """A valid reply padded past 5 MB (Content-Length set by httpx) is rejected."""
    oversized = _valid_body() + b" " * (MAX_RESPONSE_BYTES + 1)
    client = _make_client(tmp_path, lambda request: httpx.Response(200, content=oversized))
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


def test_oversized_content_length_rejected(tmp_path: Path) -> None:
    """A declared Content-Length over 5 MB is rejected even if the body itself is valid."""
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(
            200,
            headers={"Content-Length": str(MAX_RESPONSE_BYTES + 10)},
            content=_valid_body(),
        ),
    )
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


def test_body_at_size_limit_is_accepted(tmp_path: Path) -> None:
    """A valid reply of exactly 5 MB passes, so the limit is not off by one."""
    body = _valid_body()
    body += b" " * (MAX_RESPONSE_BYTES - len(body))
    assert len(body) == MAX_RESPONSE_BYTES
    client = _make_client(tmp_path, lambda request: httpx.Response(200, content=body))
    assert client.send([Message.user("hi")], [], "sys").text == "fine"


def test_deeply_nested_body_maps_to_malformed_reply(tmp_path: Path) -> None:
    """Deeply nested JSON must raise APIError, not RecursionError."""
    nested = b"[" * 50_000
    client = _make_client(tmp_path, lambda request: httpx.Response(200, content=nested))
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


@pytest.mark.parametrize(
    "raw_args",
    ["[" * 50_000, '{"a": NaN}', '{"a": Infinity}', '{"a": -Infinity}'],
)
def test_unsafe_tool_arguments_stay_raw(tmp_path: Path, raw_args: str) -> None:
    """Deeply nested JSON and NaN/Infinity constants are kept as the raw string."""
    tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {"name": "read_file", "arguments": raw_args},
        }
    ]
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=None, tool_calls=tool_calls)),
    )
    response = client.send([Message.user("hi")], [_read_tool_schema()], "sys")
    assert response.tool_requests == (
        ToolRequest(id="call_1", name="read_file", arguments=raw_args),
    )


def test_bad_content_encoding_maps_to_malformed_reply(tmp_path: Path) -> None:
    """A corrupt gzip body raises APIError (not httpx.DecodingError) and is not retried."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(
            200,
            headers={"Content-Encoding": "gzip"},
            content=f"this is not gzip {FAKE_KEY}".encode(),
        )

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    with pytest.raises(APIError, match="^malformed reply from the model API$") as exc_info:
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 1
    assert sleeps == []
    assert FAKE_KEY not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


@pytest.mark.parametrize(
    "bad_call",
    [
        {"id": "", "type": "function", "function": {"name": "read_file", "arguments": "{}"}},
        {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": {}}},
        {"id": "c1", "type": "function", "function": {"name": "read_file", "arguments": 5}},
    ],
)
def test_bad_tool_call_fields_map_to_malformed_reply(tmp_path: Path, bad_call: Any) -> None:
    """Empty ids and non-string arguments raise APIError, never ValueError."""
    client = _make_client(
        tmp_path,
        lambda request: httpx.Response(200, json=_reply(content=None, tool_calls=[bad_call])),
    )
    with pytest.raises(APIError, match="^malformed reply from the model API$"):
        client.send([Message.user("hi")], [], "sys")


def test_5xx_retry_after_is_honored_and_capped(tmp_path: Path) -> None:
    """Retry-After applies to 5xx too: 5 s is honored and 600 s is capped to 10 s."""
    for header, expected in (("5", 5.0), ("600", 10.0)):
        attempts = 0

        def handler(request: httpx.Request, header: str = header) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(503, headers={"Retry-After": header})
            return httpx.Response(200, json=_reply(content="ok"))

        sleeps: list[float] = []
        client = _make_client(tmp_path, handler, sleeps=sleeps)
        assert client.send([Message.user("hi")], [], "sys").text == "ok"
        assert sleeps == [expected]


def test_5xx_retries_exhausted(tmp_path: Path) -> None:
    """Repeated 500s raise APIError with the status after llm_max_retries + 1 attempts."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500, text=f"boom {FAKE_KEY}")

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, max_retries=2, sleeps=sleeps)
    with pytest.raises(APIError, match="^the model API returned HTTP 500$") as exc_info:
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 3
    assert sleeps == [1.0, 2.0]
    assert FAKE_KEY not in str(exc_info.value)


def test_zero_retries_means_a_single_attempt(tmp_path: Path) -> None:
    """With llm_max_retries=0 a retryable failure is raised immediately without sleeping."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(500)

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, max_retries=0, sleeps=sleeps)
    with pytest.raises(APIError):
        client.send([Message.user("hi")], [], "sys")
    assert attempts == 1
    assert sleeps == []


def test_timeout_config_covers_connect_read_write_and_pool(tmp_path: Path) -> None:
    """Every request carries llm_timeout_seconds for all four httpx timeout phases."""
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=_reply(content="ok"))

    transport = httpx.MockTransport(handler)
    client = GroqLLMClient(
        _settings(tmp_path, timeout_seconds=12.5),
        http_client=httpx.Client(transport=transport),
        sleep=lambda _seconds: None,
    )
    client.send([Message.user("hi")], [], "sys")
    assert captured[0].extensions["timeout"] == {
        "connect": 12.5,
        "read": 12.5,
        "write": 12.5,
        "pool": 12.5,
    }


def _assert_clean_exception(exc: BaseException, *forbidden: str) -> None:
    """Assert a raised error carries no secret text and no chained httpx exception."""
    text = " ".join([str(exc), repr(exc), *map(str, exc.args)])
    for secret in forbidden:
        assert secret not in text
    assert exc.__cause__ is None
    assert exc.__context__ is None


@pytest.mark.parametrize(
    "make_failure",
    [
        lambda: httpx.Response(401, text=f"bad key {FAKE_KEY}?key=abc"),
        lambda: httpx.Response(403, text=f"forbidden {FAKE_KEY}"),
        lambda: httpx.Response(400, text=f"bad request {FAKE_KEY}"),
        lambda: httpx.Response(429, text=f"slow down {FAKE_KEY}"),
        lambda: httpx.Response(500, text=f"boom {FAKE_KEY}"),
        lambda: httpx.Response(200, text=f"not json {FAKE_KEY}"),
        lambda: httpx.ReadTimeout(f"timeout {FAKE_KEY}"),
        lambda: httpx.ConnectError(f"dns {FAKE_KEY}"),
    ],
)
def test_raised_errors_never_contain_secrets_or_chain_httpx_errors(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    make_failure: Any,
) -> None:
    """Every failure path raises an LLMError with no secret, body, or chained cause."""

    def handler(request: httpx.Request) -> httpx.Response:
        failure = make_failure()
        if isinstance(failure, Exception):
            raise failure
        return failure  # type: ignore[no-any-return]

    client = _make_client(tmp_path, handler, max_retries=1)
    with caplog.at_level(logging.DEBUG, logger="assistant.llm"):
        with pytest.raises(LLMError) as exc_info:
            client.send([Message.user("PROMPT-TEXT")], [], "SYSTEM-TEXT")

    _assert_clean_exception(exc_info.value, FAKE_KEY, "bad key", "boom", "abc", "PROMPT-TEXT")
    for record in caplog.records:
        rendered = " ".join([record.getMessage(), record.exc_text or "", str(record.args)])
        assert FAKE_KEY not in rendered
        assert "PROMPT-TEXT" not in rendered
        assert record.exc_info is None


def test_logs_and_errors_never_leak_secrets_or_prompts(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """One DEBUG per attempt, one WARNING per retry, and zero secrets or prompt text."""
    attempts = 0
    secret_prompt = "TOP-SECRET-FILE-CONTENT"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(500, text=f"server leaked {FAKE_KEY} {secret_prompt}")
        return httpx.Response(200, json=_reply(content="ok"))

    sleeps: list[float] = []
    client = _make_client(tmp_path, handler, sleeps=sleeps)
    with caplog.at_level(logging.DEBUG, logger="assistant.llm"):
        client.send([Message.user(secret_prompt)], [], "SYSTEM-SECRET")

    debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
    warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(debug_records) == 2
    assert len(warning_records) == 1

    combined = "\n".join(r.getMessage() for r in caplog.records)
    assert FAKE_KEY not in combined
    assert "Authorization" not in combined
    assert secret_prompt not in combined
    assert "SYSTEM-SECRET" not in combined
