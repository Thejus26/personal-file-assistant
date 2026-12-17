# 03. Shared Types and Test Harness

- **Roadmap source**: `spec-roadmap.md`, Sprint 1 > Task 1.3 (subtasks 1.3.1 to 1.3.5)
- **Branch**: `feature/shared-types-and-test-harness`
- **Estimate**: 7.5 h
- **Status**: Not started

## 1. Overview

Create the data types every layer passes around (`models.py`) and the offline test tools every later spec uses: a scripted fake LLM, a history validator, and a temporary-sandbox fixture that includes a secret file outside the sandbox so any escape is detectable.

Business value: tests are free, deterministic and safe, and they can never touch real user files. The rule "tests never call a real LLM" depends on this spec.

Relation to the roadmap: third task of Sprint 1. Specs 05 to 21 write their tests with these helpers.

## 2. Goals and Non-Goals

**Goals**
- Immutable shared types with no dependency on other package modules.
- A `FakeLLM` that replays scripted responses and records calls.
- `assert_history_valid` that catches broken tool-call ordering.
- A `sandbox` fixture with sample files and an outside secret.

**Non-goals**
- The real LLM client (spec 13).
- Any tool logic.

## 3. Functional Requirements

1. `models.py` uses only the standard library and defines frozen dataclasses: `ToolRequest(id: str, name: str, arguments: dict[str, Any] | str)` (a `str` means the provider sent arguments that were not a JSON object; the registry rejects it with `InvalidArgumentsError`), `ToolResult(tool_call_id: str, content: str, is_error: bool = False)`, `ToolSchema(name: str, description: str, parameters: dict[str, Any])`, `Message(role: Role, content: str, tool_requests: tuple[ToolRequest, ...] = (), tool_call_id: str | None = None)` with `Role = Literal["user", "assistant", "tool"]`, and `LLMResponse(text: str, tool_requests: tuple[ToolRequest, ...] = ())`.
2. `Message` has constructors `Message.user(text)`, `Message.assistant(text, tool_requests=())` and `Message.tool(result: ToolResult)`; `Message.tool` sets `tool_call_id` from the result.
3. `Message.user("")` raises `ValueError` ("content must not be empty"). Assistant messages may have empty content only when they carry tool requests.
4. `ToolRequest.id` and `ToolSchema.name` must be non-empty, otherwise `ValueError`.
5. `LLMResponse.is_final` (property) is `True` exactly when `tool_requests` is empty.
6. `tests/fakes.py` provides `FakeLLM`, which takes a list of `LLMResponse`, returns them in order from `send(messages, tools, system)`, appends each call's arguments to `fake.calls`, and raises `AssertionError("FakeLLM script exhausted")` when asked for more responses than scripted. It can also be scripted with an exception instance, which it raises instead of returning.
7. `tests/fakes.py` provides builders: `final(text)`, `tool_call(name, arguments, id=None)` (auto-generates ids `call_1`, `call_2`, ...), and `tool_calls(*requests, text="")` for several requests in one turn.
8. `assert_history_valid(messages)` fails (with a message naming the problem) when: a tool result has no earlier request with that id; a request has no result before the next assistant or user message; results appear in a different order than their requests; the same id gets two results; or a tool message appears first in the history.
9. `tests/conftest.py` provides a fixture `sandbox` returning a `Sandbox` helper object with `root: Path` (inside `tmp_path`), the sample files from spec 01 (`notes.txt`, `meeting-2024-03.txt`, `empty.txt`, `logo.bin`, `archive/old-notes.txt`), and `secret: Path` (a file in the parent of `root`, containing the text `TOP SECRET`).
10. The `Sandbox` helper has `snapshot() -> dict[str, bytes]` (all files under `tmp_path` by relative path) and `assert_unchanged(before)` that fails when any file under `tmp_path`, including the secret, differs.
11. Every helper has its own tests in `tests/test_models.py` and `tests/test_fakes.py`, including a failing-history case for each rule in requirement 8.

## 4. Non-Functional Requirements

- **Safety**: fixtures write only under pytest's `tmp_path`; no helper reads or writes the real `sandbox/` folder or any path outside `tmp_path`.
- **Speed**: the fixture creates its files in under 50 ms; the whole harness test module runs in under 2 seconds.
- **Typing**: `mypy --strict` passes on `models.py`. Test helpers are fully annotated.
- **Immutability**: dataclasses are `frozen=True`; histories passed around are tuples, not lists, wherever the agent exposes them.

## 5. User Stories

**US-1: Script an agent run**
- Given a `FakeLLM` scripted with one tool call and one final answer
- When the agent asks it for two replies
- Then it returns them in order and `fake.calls` has two entries.

**US-2: Catch a broken history**
- Given a message list where an assistant tool request has no tool result
- When `assert_history_valid` runs
- Then it raises `AssertionError` naming the missing result's id.

**US-3: Detect an escape**
- Given the `sandbox` fixture and a snapshot taken before an operation
- When an operation changes the outside secret file
- Then `assert_unchanged` fails.

## 6. Dependencies

- Spec 01 (environment). Spec 02 is not required (`models.py` imports nothing from the package).
- Libraries: `pytest` (dev), standard library.

## 7. Data Model and Key Entities

| Entity | Fields | Notes |
|---|---|---|
| `ToolRequest` | `id`, `name`, `arguments` | the model asks for one tool call |
| `ToolResult` | `tool_call_id`, `content`, `is_error` | `content` is the observation text |
| `ToolSchema` | `name`, `description`, `parameters` | `parameters` is a JSON schema object |
| `Message` | `role`, `content`, `tool_requests`, `tool_call_id` | one history entry |
| `LLMResponse` | `text`, `tool_requests` | one model reply |
| `Sandbox` (test only) | `root`, `secret`, `snapshot()`, `assert_unchanged()` | temp sandbox helper |

Terminology used across all specs: **sandbox root** (the resolved folder), **model-supplied path** (a string argument from the model), **sandbox-relative path** (a path shown relative to the root), **observation** (the text of a tool result sent back to the model).

## 8. Interface Contracts

```python
class LLMClient(Protocol):          # defined in spec 13; FakeLLM must satisfy it
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             system: str) -> LLMResponse: ...
```

`FakeLLM.calls` is a list of `(messages_snapshot: tuple[Message, ...], tools: tuple[ToolSchema, ...], system: str)`.

## 9. Edge Cases and Error Handling

- `arguments` is a plain `dict` inside a frozen dataclass; equality works, hashing is not supported and no spec relies on it.
- An unscripted extra call to `FakeLLM` fails the test loudly instead of returning a default.
- Two tool requests in one turn with the same id: `assert_history_valid` fails.
- The fixture's secret file must sit **outside** `sandbox.root` but inside `tmp_path`, so it is cleaned up automatically.
- On Windows, files in `tmp_path` may be locked briefly by antivirus; the fixture does not delete anything itself.

## 10. Open Questions and Assumptions

- **Assumption**: `Message` carries tool requests and the tool call id in one type rather than separate types; provider-specific shapes are converted inside `llm.py` (spec 13).
- **Open**: whether `ToolRequest.arguments` should be validated as JSON-serialisable here; deferred to the registry (spec 07).

## 11. Milestones

1. **M1** (2.5 h): `models.py` and `tests/test_models.py`.
2. **M2** (2 h): `FakeLLM`, builders and their tests.
3. **M3** (1.5 h): `assert_history_valid` with a failing case per rule.
4. **M4** (1.5 h): `conftest.py` sandbox fixture with `snapshot` and `assert_unchanged`.
