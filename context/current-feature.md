# Current Feature: tool-registry

## Status

In Progress

## Goals

Source: `context/specs/07-tool-registry.md` (roadmap Sprint 3 > Task 3.1, subtasks 3.1.1 to 3.1.4). Branch: `feature/tool-registry`. Estimate 6.5 h.

The registry is the boundary where untrusted model output (tool name + arguments) is checked before any tool code runs. It stores each tool's schema and function, validates arguments, runs the tool, and converts every failure into a typed `ToolError`.

### Deliverables

1. `src/assistant/tools/registry.py`: `ToolFunction` alias and `ToolRegistry`.
2. `tests/test_registry.py`: one test module for the registry, offline, no LLM.
3. `requirements.txt`: add `jsonschema` (pinned; latest at load time is `4.26.0`).
4. `requirements-dev.txt`: add `types-jsonschema` (pinned; latest at load time is `4.26.0.20261006`).
5. Record the `jsonschema`-over-`pydantic` decision (spec M1) in the module docstring and in `README.md` notes.

### Key signatures

```python
ToolFunction = Callable[[dict[str, Any]], str]

class ToolRegistry:
    def register(self, schema: ToolSchema, function: ToolFunction) -> None: ...
    def schemas(self) -> tuple[ToolSchema, ...]: ...   # registration order
    def names(self) -> tuple[str, ...]: ...            # registration order
    def execute(self, name: str, arguments: object) -> str: ...
```

Existing types (do not change): `ToolSchema(name: str, description: str, parameters: dict[str, Any])` is a frozen dataclass in `models.py` (empty name already raises `ValueError`). Errors in `errors.py`: `ToolError` > `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError` (all plain subclasses, no custom `__init__`).

### Behaviour (spec section 3 and 9)

`register`:
- Duplicate `schema.name` raises `ValueError`.
- `parameters` fails `Validator.check_schema` (any `jsonschema.SchemaError`) raises `ValueError`.
- `parameters.get("type") != "object"` raises `ValueError`.
- Build one compiled validator per tool here, not per call.

`execute(name, arguments)`, in this order:
1. `name` not a `str`: `UnknownToolError("unknown tool")`.
2. `name` not registered: `UnknownToolError(f"unknown tool '{clean}'")`, where `clean` has control characters removed and is cut to 64 characters.
3. `arguments` not a `dict`: `InvalidArgumentsError("arguments must be a JSON object")`.
4. Validate against `schema.parameters`. On failure raise `InvalidArgumentsError(f"invalid arguments for '{name}': {path/rule}")`.
5. Call `function(dict(arguments))` (shallow copy, so the tool cannot mutate the caller's dict).
6. `ToolError` from the function is re-raised unchanged.
7. Any other `Exception` becomes `ToolExecutionError(f"tool '{name}' failed ({type(exc).__name__})")` with `raise ... from exc`. Exception text is never included (it may hold absolute host paths).
8. Non-`str` return becomes `ToolExecutionError(f"tool '{name}' returned a non-text result")`.
9. One `DEBUG` log line per execution: tool name and duration only (`time.perf_counter`). Never log arguments.

### Design trap to handle: messages must not echo values

`jsonschema`'s `ValidationError.message` embeds the offending instance (for example `5 is not of type 'string'`, or `'abc' is too short`). Do not use `error.message` as-is. Build the message from the structured fields instead:
- `error.validator` (the violated keyword: `required`, `type`, `additionalProperties`, `minLength`, ...)
- `error.absolute_path` (where) and `error.validator_value` (the schema's expected value, which is schema-controlled and safe).
- For `required`, the missing property name comes from the schema and is safe: `'path' is a required property`.
- For `additionalProperties`, the extra key names are model-controlled text. Do not echo them; say `unexpected property` plus the path, or bound and sanitize them.
- Sanitize and bound any path segment that came from the model (control characters removed, cut to 64 characters), the same way as the tool name.
- Pick one error deterministically (for example `best_match` or the first by `sorted(..., key=lambda e: list(e.absolute_path))`) so tests are stable.

### Errors (who sees what)

| Error | Raised when | Surfaced as |
|---|---|---|
| `ValueError` | duplicate name, invalid schema, non-object schema | programming error at startup, crashes the app (not an observation) |
| `UnknownToolError` | name not a string or not registered | caught by the loop boundary (spec 14/15), returned to the model as an observation |
| `InvalidArgumentsError` | arguments not a dict, or schema violation | same |
| `ToolExecutionError` | tool raised a non-`ToolError`, or returned a non-string | same |
| any `ToolError` from a tool (for example `SandboxError`) | tool's own check failed | passes through unchanged, same |

### Test scenarios (`tests/test_registry.py`)

All use tiny in-test tool functions and a `ToolSchema` with `additionalProperties: false`. No LLM and no real files.
- Normal call returns the tool's text.
- `register` duplicate name raises `ValueError`.
- `register` invalid schema (for example `{"type": "object", "properties": 5}`) raises `ValueError`; non-object schema (`{"type": "string"}`) raises `ValueError`.
- `schemas()` and `names()` keep registration order.
- Unknown tool raises `UnknownToolError("unknown tool 'delete_file'")` and runs nothing (US-1).
- Unknown name with control characters and 200 characters: message is cleaned and cut to 64.
- Non-string name raises `UnknownToolError("unknown tool")`.
- Non-object arguments (`"x"`, `[]`, `None`) raise `InvalidArgumentsError("arguments must be a JSON object")`.
- Missing required field: message names the tool and `'path' is a required property`; tool not run (US-2).
- Wrong type (`{"path": 5}`): `InvalidArgumentsError`, message names `path`.
- Extra property: `InvalidArgumentsError`.
- A `ToolError` subclass raised by the tool passes through as the same object.
- `OSError` raised by the tool becomes `ToolExecutionError` with `__cause__` the `OSError`; message has the class name but not the exception text.
- Bug-style `KeyError` becomes `ToolExecutionError` with `__cause__` the `KeyError` (US-3).
- Non-string return value raises `ToolExecutionError("... returned a non-text result")`.
- Tool that mutates its arguments does not change the caller's dict.
- Secret-value check: send a sentinel value (for example `"SECRET-123"`) as a wrong-typed, too-short and extra-key argument, and make a tool raise `OSError("C:\\Users\\x\\SECRET-456")`; assert neither sentinel appears in `str(exc)` for any raised error.
- A `DEBUG` log record is emitted with the tool name and no argument values (`caplog`).

### Definition of done

- `.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .` and `-m mypy src` all pass.
- Every `register`/`execute` requirement in spec section 3 has a test.

## Notes

### Boundaries

- **Isolation (spec section 4)**: `registry.py` imports only `assistant.models`, `assistant.errors`, `jsonschema`, and the standard library. No imports from `_sandbox`, `config`, `llm` or `agent`.
- **Import direction**: specs 09 to 12 import the registry to register tools; spec 14 (agent loop) calls `execute`. The registry never imports them.
- **No dynamic code**: never `eval`, `exec`, `importlib`, `getattr` on the model-supplied name. Look the tool up with a plain `dict` key.
- **Logging**: `logger = logging.getLogger(__name__)`; no `print`.
- **Performance**: under 2 ms per call for arguments under 1 KB, so compile validators at registration, not per call.
- **Typing**: `mypy --strict` clean on `src`; `types-jsonschema` goes in `requirements-dev.txt`.

### Decisions and assumptions

- `jsonschema` over `pydantic`: tool schemas are already JSON schemas that go to the model, so one source of truth. Use `Draft202012Validator` (check the installed version supports it) and `Draft202012Validator.check_schema` at registration.
- Remote `$ref` resolution: tool schemas are self-contained. If a schema's `$ref` makes validation itself raise a non-`ValidationError` at call time, treat it as a `ToolExecutionError` rather than letting it escape (decide at start; add a test if handled).
- Empty strings (`{"path": ""}`) pass the registry; each tool sets `minLength` and the guard rejects later (spec section 9).
- Open question from the spec: a global cap on argument string length is not set here; each tool's schema sets `maxLength`.
- Out of scope: the tools' own logic (specs 09 to 11), turning errors into observations (spec 15), parallel execution.

### Housekeeping

- No `graphify-out/graph.json` exists yet, so the graph step was skipped; signatures above come from `errors.py` and `models.py` directly.
- `jsonschema` is not installed in `.venv` yet. Install after pinning, through `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` and `-r requirements-dev.txt`.
- Create branch `feature/tool-registry` at `start` (currently on `master`).

## History

- **path-guard** (`feature/path-guard`): Added `src/assistant/tools/_sandbox.py` (`resolve_in_sandbox`, `validate_new_name`, `display_path`), `tests/test_sandbox_guard.py`, and documented the check-then-use race in `README.md`.
- **hostile-path-tests** (`feature/hostile-path-tests`): Added `tests/test_sandbox.py` with `make_link` and full hostile-path, symlink/junction, look-alike, name-trick, `validate_new_name`, `display_path`, error-text, positive, and long-path tests.
