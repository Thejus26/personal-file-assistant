# 07. Tool Registry

- **Roadmap source**: `spec-roadmap.md`, Sprint 3 > Task 3.1 (subtasks 3.1.1 to 3.1.4)
- **Branch**: `feature/tool-registry`
- **Estimate**: 6.5 h
- **Status**: Not started

## 1. Overview

The registry holds each tool's JSON schema and function, validates the model's arguments against the schema, runs the tool, and converts every failure into a typed `ToolError`. It is the boundary where untrusted model output (tool name and arguments) is checked before any tool code runs.

Business value: tools stay small because argument checking, unknown-tool handling and error wrapping live in one place, and the agent loop can treat every failure uniformly.

Relation to the roadmap: first task of Sprint 3. Specs 09 to 12 register tools here; spec 14 calls `execute`.

## 2. Goals and Non-Goals

**Goals**
- Register tools by name with a schema and a function; reject duplicates.
- Validate arguments against the schema before execution.
- Wrap all failures as `ToolError` subclasses with the cause chained.

**Non-goals**
- The tools' own logic (specs 09 to 11).
- Turning errors into observations (spec 15 does that at the loop boundary).
- Parallel tool execution.

## 3. Functional Requirements

1. `src/assistant/tools/registry.py` defines `ToolFunction = Callable[[dict[str, Any]], str]` and `class ToolRegistry`.
2. `register(schema: ToolSchema, function: ToolFunction) -> None` stores the tool. A second registration with the same `schema.name` raises `ValueError`. A schema whose `parameters` is not a valid JSON schema (per the validation library's own check) or is not of `"type": "object"` raises `ValueError`.
3. `schemas() -> tuple[ToolSchema, ...]` returns the schemas in registration order.
4. `names() -> tuple[str, ...]` returns the registered names in registration order.
5. `execute(name: str, arguments: object) -> str` runs one tool and returns its observation text.
6. If `name` is not registered, `execute` raises `UnknownToolError` with the message `unknown tool '<name>'`, where `<name>` is cut to 64 characters and has control characters removed.
7. If `arguments` is not a `dict`, `execute` raises `InvalidArgumentsError("arguments must be a JSON object")`.
8. Arguments are validated against `schema.parameters` with the JSON Schema library chosen in M1. A failure raises `InvalidArgumentsError` whose message names the tool, the argument path and the violated rule (for example `invalid arguments for 'read_file': 'path' is a required property`). The message never contains an argument value.
9. A `ToolError` raised by the tool function is re-raised unchanged.
10. Any other `Exception` raised by the tool function is wrapped as `ToolExecutionError(f"tool '{name}' failed ({type(exc).__name__})")` with `raise ... from exc`. The original exception text is not included in the message, because it may contain absolute host paths.
11. The registry logs one `DEBUG` line per execution with tool name and duration. It does not log arguments.
12. The registry never calls `eval`, `exec` or any dynamic import on the tool name or arguments.
13. `tests/test_registry.py` covers: normal call, duplicate name, invalid schema, unknown tool, non-object arguments, missing required field, wrong type, extra property (the schema sets `additionalProperties: false`), a `ToolError` passing through unchanged, an `OSError` wrapped, and a bug-style `KeyError` wrapped, plus that no message contains an argument value.

## 4. Non-Functional Requirements

- **Security**: error messages never echo argument values or exception text; the tool name in a message is bounded in length.
- **Performance**: validation plus dispatch overhead is under 2 ms per call for arguments under 1 KB.
- **Typing**: `mypy --strict` passes (add `types-jsonschema` to `requirements-dev.txt` if `jsonschema` is chosen).
- **Isolation**: the registry imports only `models`, `errors`, the validation library and the standard library.

## 5. User Stories

**US-1: Unknown tool**
- Given a registry with the three file tools
- When the model requests `delete_file`
- Then `UnknownToolError("unknown tool 'delete_file'")` is raised and nothing runs.

**US-2: Bad arguments**
- Given `read_file` requires `path`
- When the model sends `{}`
- Then `InvalidArgumentsError` names the missing `path` and the tool does not run.

**US-3: Tool bug is contained**
- Given a tool function that raises `KeyError`
- When `execute` runs it
- Then a `ToolExecutionError` is raised with the `KeyError` as `__cause__`.

## 6. Dependencies

- Specs 02 (errors) and 03 (`ToolSchema`).
- Library: **`jsonschema`** (assumed choice, see section 10), pinned in `requirements.txt`, with `types-jsonschema` in `requirements-dev.txt`.

## 7. Data Model and Key Entities

`ToolRegistry` holds an ordered mapping `name -> (ToolSchema, ToolFunction)`, plus one compiled validator per tool built at registration time.

## 8. Interface Contracts

```python
ToolFunction = Callable[[dict[str, Any]], str]

class ToolRegistry:
    def register(self, schema: ToolSchema, function: ToolFunction) -> None: ...
    def schemas(self) -> tuple[ToolSchema, ...]: ...
    def names(self) -> tuple[str, ...]: ...
    def execute(self, name: str, arguments: object) -> str: ...
```

Raises: `ValueError` (registration misuse, a programming error), `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`, and any `ToolError` raised by a tool.

## 9. Edge Cases and Error Handling

- Arguments with extra keys when the schema forbids them: `InvalidArgumentsError`.
- Arguments of the right type but empty (`{"path": ""}`): the registry accepts them (schema `minLength` is set per tool); the guard rejects them later.
- `name` of the wrong type (not a string): `UnknownToolError` with the fixed text `unknown tool`.
- A tool returning a non-string: `ToolExecutionError("tool '<name>' returned a non-text result")`.
- Very large argument values: no limit here; the LLM client and tool schemas bound them (`maxLength` on strings).
- Tool function mutates the arguments dict: the registry passes a shallow copy.

## 10. Open Questions and Assumptions

- **Assumption**: `jsonschema` is used rather than `pydantic`, because tool schemas are already JSON schemas that go to the model. The roadmap leaves this open (subtask 3.1.2).
- **Open**: whether to cap the length of argument strings globally (for example 1,000 characters) to bound memory; this spec leaves it to each tool's schema.

## 11. Milestones

1. **M1** (2 h): choose and install the validation library, record the decision, implement validation.
2. **M2** (1.5 h): registry class, registration rules, `schemas`, `names`.
3. **M3** (2 h): `execute` with the error mapping.
4. **M4** (1 h): `tests/test_registry.py`.
