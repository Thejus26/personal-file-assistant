# Current Feature: shared-types-and-test-harness

## Status

In Progress

## Goals

Source spec: `context/specs/03-shared-types-and-test-harness.md` (Roadmap Sprint 1 > Task 1.3). Branch: `feature/shared-types-and-test-harness`. Estimate 7.5 h.

Create the immutable data types every layer passes around and the offline test tools every later spec uses: a scripted fake LLM, a history validator, and a sandbox fixture with an outside secret file so any escape is detectable.

### Deliverables

| # | File | Content |
|---|---|---|
| 1 | `src/assistant/models.py` | Frozen dataclasses, stdlib only |
| 2 | `tests/test_models.py` | Tests for every model rule (M1) |
| 3 | `tests/fakes.py` | `FakeLLM`, `final`, `tool_call`, `tool_calls`, `assert_history_valid` (M2, M3) |
| 4 | `tests/test_fakes.py` | Tests for every helper, one failing-history case per rule (M2, M3) |
| 5 | `tests/conftest.py` | `Sandbox` helper and `sandbox` fixture (M4) |
| 6 | `tests/test_sandbox_fixture.py` (or inside `test_fakes.py`) | Tests for fixture, `snapshot`, `assert_unchanged` (US-3) |

### Milestones

1. **M1** (2.5 h): `models.py` and `tests/test_models.py`.
2. **M2** (2 h): `FakeLLM`, builders and their tests.
3. **M3** (1.5 h): `assert_history_valid` with a failing case per rule.
4. **M4** (1.5 h): `conftest.py` sandbox fixture with `snapshot` and `assert_unchanged`.

### Key Signatures

```python
# src/assistant/models.py  (imports: __future__, dataclasses, typing only)
Role = Literal["user", "assistant", "tool"]

@dataclass(frozen=True)
class ToolRequest:
    id: str
    name: str
    arguments: dict[str, Any] | str   # str = provider sent non-object arguments
    # __post_init__: empty id -> ValueError

@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str
    content: str
    is_error: bool = False

@dataclass(frozen=True)
class ToolSchema:
    name: str
    description: str
    parameters: dict[str, Any]
    # __post_init__: empty name -> ValueError

@dataclass(frozen=True)
class Message:
    role: Role
    content: str
    tool_requests: tuple[ToolRequest, ...] = ()
    tool_call_id: str | None = None
    @classmethod
    def user(cls, text: str) -> Message: ...           # "" -> ValueError("content must not be empty")
    @classmethod
    def assistant(cls, text: str, tool_requests: tuple[ToolRequest, ...] = ()) -> Message: ...
                                                       # empty text allowed only with tool_requests
    @classmethod
    def tool(cls, result: ToolResult) -> Message: ...  # tool_call_id = result.tool_call_id

@dataclass(frozen=True)
class LLMResponse:
    text: str
    tool_requests: tuple[ToolRequest, ...] = ()
    @property
    def is_final(self) -> bool: ...                    # True iff tool_requests is empty
```

```python
# tests/fakes.py
class FakeLLM:
    calls: list[tuple[tuple[Message, ...], tuple[ToolSchema, ...], str]]
    def __init__(self, script: Sequence[LLMResponse | Exception]) -> None: ...
    def send(self, messages: Sequence[Message], tools: Sequence[ToolSchema],
             system: str) -> LLMResponse: ...
        # records (tuple(messages), tuple(tools), system) BEFORE returning/raising
        # exception instance in script -> raised; exhausted -> AssertionError("FakeLLM script exhausted")

def final(text: str) -> LLMResponse: ...
def tool_call(name: str, arguments: dict[str, Any] | str, id: str | None = None) -> LLMResponse: ...
    # auto ids call_1, call_2, ... (module-level counter; reset between tests, see Notes)
def tool_calls(*requests: ToolRequest, text: str = "") -> LLMResponse: ...
def assert_history_valid(messages: Sequence[Message]) -> None: ...

# tests/conftest.py
@dataclass
class Sandbox:
    root: Path
    secret: Path
    def snapshot(self) -> dict[str, bytes]: ...        # every file under tmp_path, key = relative posix path
    def assert_unchanged(self, before: dict[str, bytes]) -> None: ...

@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox: ...
```

### `assert_history_valid` rules (each needs a failing test)

1. Tool result with no earlier request of that id -> fail, message names the id.
2. Request with no result before the next assistant or user message (or end of history) -> fail, message names the missing id (US-2).
3. Results in a different order than their requests -> fail.
4. Same id gets two results -> fail.
5. A tool message first in the history -> fail.
6. Edge case: two requests in one turn with the same id -> fail.

### Errors

- No `AssistantError` subclass is raised by this feature. `models.py` raises plain `ValueError` for invalid construction; test helpers raise `AssertionError`.
- `ToolRequest.arguments` as `str` is only carried here; the registry (spec 07) rejects it with `InvalidArgumentsError`, surfaced to the model as an error observation.

### Test Scenarios (offline, no real LLM)

`tests/test_models.py`
- Frozen: assigning to any field raises `FrozenInstanceError`.
- `Message.user("")` raises `ValueError` matching "content must not be empty".
- `Message.assistant("")` without requests raises `ValueError`; with a request it is allowed.
- `Message.tool(result)` sets `role == "tool"`, `content`, `tool_call_id`.
- `ToolRequest(id="")` and `ToolSchema(name="")` raise `ValueError`.
- `LLMResponse.is_final` True with no requests, False with one.
- `ToolRequest` with equal dict arguments compares equal; `ToolRequest.arguments` may be a `str`.
- Import check: `models.py` imports nothing from `assistant.*`.

`tests/test_fakes.py`
- US-1: script `[tool_call(...), final(...)]`; two `send` calls return them in order; `len(fake.calls) == 2`.
- Third call raises `AssertionError("FakeLLM script exhausted")`.
- Exception instance in script is raised; the call is still recorded.
- `calls` stores tuple snapshots (mutating the original list afterwards does not change the record).
- `tool_call` auto-ids `call_1`, `call_2`; explicit id honoured; `tool_calls` builds several requests in one turn with `text`.
- `FakeLLM` structurally satisfies the `LLMClient` signature (mypy-checked via a typed Protocol in the test).
- `assert_history_valid`: one valid case (single call, multi-call, final-only) and one failing case per rule above, matching the message text.

`tests/test_sandbox_fixture.py`
- `sandbox.root` is inside `tmp_path`; `secret` is in `root.parent`, outside `root`, contains `TOP SECRET`.
- Sample files exist: `notes.txt`, `meeting-2024-03.txt`, `empty.txt` (0 bytes), `logo.bin` (contains `0x00`), `archive/old-notes.txt`.
- `snapshot()` includes the secret; `assert_unchanged` passes with no change and fails after modifying, adding, or deleting a file, including the secret (US-3).
- Fixture never touches the repo `sandbox/` folder.

## Notes

### Boundaries

- `models.py` imports only the standard library (`from __future__ import annotations`, `dataclasses`, `typing`). It must not import `errors`, `config` or any other package module.
- Import direction: `tests/*` -> `assistant.models`; `assistant.*` never imports from `tests`.
- `tests/fakes.py` and `tests/conftest.py` are test-only. `tests/__init__.py` already exists, so `from tests.fakes import ...` works from test modules.
- `FakeLLM` must satisfy the `LLMClient` protocol (defined in spec 13); do not define the protocol in `src/` yet.

### Design decisions (explain the why)

- Frozen dataclasses so history cannot be mutated by accident; histories exposed by the agent are tuples.
- `arguments` stays a plain `dict` inside a frozen dataclass: equality works, hashing is not supported and no spec relies on it.
- `Message` carries tool requests and tool call id in one type; provider-specific shapes are converted in `llm.py` (spec 13).
- `FakeLLM` fails loudly when the script is exhausted instead of returning a default, so an unexpected extra model call breaks the test.
- Auto-generated ids need a counter local to each use; prefer a counter that tests can reset (for example an autouse fixture in `conftest.py`) so ids are deterministic per test.
- Open (deferred to spec 07): validating that `arguments` is JSON-serialisable.

### Safety, speed, typing

- Fixtures write only under pytest `tmp_path`. No helper reads or writes the real `sandbox/` folder or any path outside `tmp_path`. The fixture deletes nothing itself (Windows antivirus may lock files briefly).
- The secret file sits in `root.parent` (inside `tmp_path`, outside `root`) so it is cleaned up automatically.
- Fixture builds files in under 50 ms; harness test modules run in under 2 s.
- `mypy --strict` must pass on `models.py` (run `.\.venv\Scripts\python.exe -m mypy src`). Test helpers are fully annotated.
- Sample file content mirrors the local `sandbox/` samples (`notes.txt` ~4 lines, `meeting-2024-03.txt` ~20 lines, `empty.txt` 0 bytes, `logo.bin` with a `0x00` byte, `archive/old-notes.txt` 2 lines), but is generated in code, not copied from the repo folder.

### Verification commands (all through `.venv`)

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
```

### Context

- Graphify graph does not exist (`graphify-out/graph.json` absent), so discovery was done from the spec and existing source. Existing modules: `src/assistant/errors.py` (typed `AssistantError` hierarchy), `src/assistant/config.py` (`Settings`, `load_settings`). Existing tests: `tests/test_errors.py`, `tests/test_config.py`, `tests/test_package.py`.
- Dependencies: spec 01 (environment). Spec 02 not required. Specs 05 to 21 build their tests on these helpers.

## History

- **errors-and-configuration** (2026-12-17): Added typed `AssistantError` hierarchy (`src/assistant/errors.py`), frozen `Settings` and `load_settings` with `.env` loading and sandbox root validation (`src/assistant/config.py`), and offline unit tests (`tests/test_errors.py`, `tests/test_config.py`).
- **environment-and-tooling** (2026-12-17): Set up `.venv`, pinned `requirements.txt` and `requirements-dev.txt`, `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, `.gitignore`, local `sandbox/` samples, and `README.md` setup instructions.
