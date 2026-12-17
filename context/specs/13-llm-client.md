# 13. LLM Client

- **Roadmap source**: `spec-roadmap.md`, Sprint 4 > Task 4.1 (subtasks 4.1.1 to 4.1.5)
- **Branch**: `feature/llm-client`
- **Estimate**: 9 h
- **Status**: Not started

## 1. Overview

A thin wrapper around the chosen LLM provider, hidden behind a small `LLMClient` protocol. The agent loop and every test depend only on the protocol, so tests use `FakeLLM` and the provider can be replaced.

Business value: isolates the one part of the system that talks to the network, with timeouts, bounded retries and error mapping, so the loop never sees provider-specific shapes or raw HTTP errors.

Relation to the roadmap: first task of Sprint 4. Used by specs 14, 19 and 22.

## 2. Goals and Non-Goals

**Goals**
- Choose a provider and model and record the request and result formats.
- Convert `Message` and `ToolSchema` objects into the provider's request and parse replies into `LLMResponse`.
- Apply timeouts and a bounded retry; map failures to `LLMError` subclasses.

**Non-goals**
- Streaming, multiple providers at once, token counting, caching.
- Any tool or file logic.

## 3. Functional Requirements

1. **Decision (subtask 4.1.1)**: choose the provider and model, read its tool-use documentation (use `/research`), and record in `docs/llm-provider.md`: endpoint, authentication header, how tools are described, how a tool request appears in a reply, and how a tool result is sent back. Update `.env.example` if the model name format needs a note.
2. `llm.py` defines `class LLMClient(Protocol)` with `send(self, messages: Sequence[Message], tools: Sequence[ToolSchema], system: str) -> LLMResponse`.
3. `build_llm_client(settings: Settings, http_client: httpx.Client | None = None) -> LLMClient` returns the real client. Passing an `httpx.Client` lets tests inject `httpx.MockTransport`. (`httpx` is assumed; see section 10.)
4. The real client sends one HTTPS request per `send` with a timeout of `settings.llm_timeout_seconds` covering connect, read, write and pool.
5. The request builder converts: the `system` string; each `Message` (user, assistant with tool requests, tool result with its call id); each `ToolSchema` as a function definition.
6. The reply parser returns `LLMResponse(text, tool_requests)`. Tool-call arguments that arrive as a JSON string are parsed; if the string is not valid JSON or not a JSON object, the raw string is kept in `ToolRequest.arguments` (the registry then rejects it as `InvalidArgumentsError`, and the model sees the error).
7. A reply with neither text nor tool requests raises `APIError("the model returned an empty reply")`.
8. Duplicate tool-call ids inside one reply raise `APIError("duplicate tool call ids")`.
9. Error mapping: `httpx.TimeoutException` becomes `LLMTimeoutError`; HTTP 429 becomes `RateLimitError`; HTTP 401 and 403 become `APIError("authentication failed")`; other non-2xx statuses and transport errors become `APIError(f"the model API returned HTTP {status}")` or `APIError("could not reach the model API")`; a reply that is not valid JSON or lacks the expected fields becomes `APIError("malformed reply from the model API")`.
10. Retry: only for timeouts, 429 and HTTP 5xx, up to `settings.llm_max_retries` extra attempts. The wait before retry n is `min(2 ** (n - 1), 10)` seconds, or the `Retry-After` header when present, capped at 10 seconds. The sleep function is injectable (`sleep: Callable[[float], None] = time.sleep`) so tests do not wait. After the last failure the last mapped error is raised.
11. Error messages never contain the API key, request headers, the request body, the response body, or the URL query string.
12. The client logs one `DEBUG` line per attempt (attempt number, status or error class, duration) and one `WARNING` per retry. It never logs headers, keys or prompts.
13. `FakeLLM` (spec 03) satisfies the protocol; `mypy` verifies this in a test module that assigns it to a variable annotated `LLMClient`.
14. `tests/test_llm_client.py` (mock transport only) covers: text-only reply; tool-request reply; several tool requests; arguments that are invalid JSON; arguments that are a JSON list; empty reply; duplicate ids; 401; 429 then success; 500 then success; timeout then success; retries exhausted; malformed JSON body; missing fields; a `Retry-After` of 2 seconds is honored (recorded sleep) and one of 600 is capped to 10; no secret in any exception message or log record.
15. `tests/test_live_llm.py` is created in spec 22, not here.

## 4. Non-Functional Requirements

- **Security**: the API key lives only in `Settings` (excluded from `repr`) and in the one request header; never in logs, messages, tests or fixtures (tests use the fake key `test-key`).
- **Reliability**: worst-case time for one `send` is bounded: `(llm_max_retries + 1) * llm_timeout_seconds + total backoff` (default: 3 x 30 s + 3 s = 93 s).
- **Privacy**: the full prompt, including file contents, is sent to the provider; the README states this (spec 23).
- **Typing**: `mypy --strict` passes; provider JSON is parsed into typed structures at the boundary.

## 5. User Stories

**US-1: Plain answer**
- Given a mocked provider reply with only text
- When the agent calls `send`
- Then it receives `LLMResponse(text=..., tool_requests=())`.

**US-2: Tool request**
- Given a mocked reply asking for `read_file` with arguments `{"path": "notes.txt"}`
- When `send` parses it
- Then `tool_requests` holds one `ToolRequest` with that id, name and a parsed argument dict.

**US-3: Rate limited**
- Given the provider answers 429 once and then succeeds
- When `send` runs
- Then it waits per `Retry-After`, retries once and returns the reply.

**US-4: Key never leaks**
- Given a 401 response
- When `send` raises
- Then the message is `authentication failed` and contains no key text.

## 6. Dependencies

- Specs 02 (errors, `Settings`) and 03 (`Message`, `ToolSchema`, `LLMResponse`, `FakeLLM`).
- External: the chosen LLM provider's HTTP API.
- Library: `httpx` (assumed), pinned in `requirements.txt` when this spec is implemented.

## 7. Data Model and Key Entities

Provider request and reply shapes are internal to `llm.py` and documented in `docs/llm-provider.md`. Public entities are the shared models from spec 03.

## 8. Interface Contracts

```python
class LLMClient(Protocol):
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             system: str) -> LLMResponse: ...

def build_llm_client(settings: Settings, http_client: httpx.Client | None = None) -> LLMClient: ...
```

Raises: `APIError`, `RateLimitError`, `LLMTimeoutError` (all `LLMError`).

## 9. Edge Cases and Error Handling

- A provider reply with text and tool requests together: both are kept; the agent treats it as a tool turn.
- A response body larger than 5 MB: treated as `APIError("malformed reply from the model API")` (size checked before parsing).
- DNS or TLS failure: `APIError("could not reach the model API")`.
- `Retry-After` given as an HTTP date instead of seconds: ignored, default backoff used.
- A 4xx other than 401, 403 and 429 (for example 400 for a bad request): not retried, mapped to `APIError` with the status code only.
- Clock or sleep patched in tests: no real waiting anywhere in the default suite.

## 10. Open Questions and Assumptions

- **Open (blocking for M2)**: which provider and model? The sources name none (roadmap open question 1).
- **Assumption**: direct HTTP with `httpx` instead of a provider SDK, so tests can use `httpx.MockTransport` as the project standards require. If the provider's SDK is preferred, the test approach changes.
- **Assumption**: defaults of 2 retries and a 30 second timeout (spec 02).

## 11. Milestones

1. **M1** (2 h): provider chosen, formats documented.
2. **M2** (1.5 h): protocol and request builder.
3. **M3** (2 h): reply parsing.
4. **M4** (2 h): error mapping, timeout, bounded retry.
5. **M5** (1.5 h): `tests/test_llm_client.py`.
