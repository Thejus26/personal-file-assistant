# 15. Loop Guards and Error Handling

- **Roadmap source**: `spec-roadmap.md`, Sprint 4 > Task 4.3 (subtasks 4.3.1 to 4.3.4)
- **Branch**: `feature/loop-guards`
- **Estimate**: 4.5 h
- **Status**: Not started

## 1. Overview

Makes the loop safe to run: it always ends, and tool failures become observations the model can react to instead of crashes. Covers the step limit and the error boundary at the point where tools are dispatched.

Business value: a refused path, a missing file or a name clash must not crash the assistant. They are information for the model. The step limit stops a confused model from looping forever.

Relation to the roadmap: Task 4.3, extending spec 14. Merge specs 14, 15 and 16 in the same release; between them a `ToolError` would still crash the loop.

## 2. Goals and Non-Goals

**Goals**
- Raise `MaxIterationsError` when the step limit is reached, with a valid history.
- Catch `ToolError` at the dispatch boundary and return its text as the tool result.
- Let API and configuration errors propagate unchanged.

**Non-goals**
- Truncating observations (spec 16).
- Retrying failed calls automatically.
- A repeat-call guard (not in the sources).
- Logging (spec 17).

## 3. Functional Requirements

**Step limit**
1. If `max_iterations` model calls have happened in one `run` and the last reply still contains tool requests, the loop first executes and answers those requests (so the history stays valid) and then raises `MaxIterationsError(iterations=max_iterations)`.
2. After `MaxIterationsError` the history is not rolled back; it ends with tool results and is valid for a later `run`.

**Error boundary**
3. Inside the dispatch step, a `ToolError` (any subclass, including `SandboxError`, `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`) is caught. The tool result is `ToolResult(tool_call_id=id, content=f"Error: {exc}", is_error=True)`.
4. Messages come from specs 05, 07 and 09 to 11 and contain only sandbox-relative display paths and fixed wording. The agent adds no absolute path.
5. `LLMError`, `ConfigError`, `MaxIterationsError` and `KeyboardInterrupt` are not caught by the dispatch boundary and propagate unchanged.
6. The agent does not catch bare `Exception`. The registry already wraps unexpected tool exceptions (spec 07).
7. A failed call counts as an ordinary step toward the limit, and the loop never retries it on its own.
8. A request that fails does not prevent the remaining requests in the same reply from running.

**Tests**
9. `tests/test_agent_guards.py` covers: a model that never gives a final answer hits the limit and raises `MaxIterationsError` with the right count; the history is valid after the error; a tool raising `SandboxError` becomes an observation and the next model call sees it; the same for `UnknownToolError`, `InvalidArgumentsError` and `ToolExecutionError`; a model that recovers after a refused path by asking for a valid path; one failing and one succeeding request in the same reply; `APIError`, `RateLimitError` and `LLMTimeoutError` propagate; `ConfigError` propagates; the failed call consumes an iteration; `max_iterations=1` with a first reply that asks for a tool executes it and then raises.

## 4. Non-Functional Requirements

- **Boundedness**: at most `max_iterations` LLM calls per `run`; at most `max_iterations * (requests per reply)` tool executions.
- **Safety**: no absolute host path appears in any observation produced by the agent's own code.
- **Typing**: `mypy --strict` passes.

## 5. User Stories

**US-1: Step limit**
- Given a model that keeps requesting `list_files`
- When `run` reaches `max_iterations`
- Then `MaxIterationsError` is raised and the history contains a result for every request.

**US-2: Refused path is a lesson, not a crash**
- Given the model asks to read `../secret.txt`
- When the guard refuses
- Then the model receives `Error: path is outside the sandbox` as the tool result and the loop continues.

**US-3: API failure is not hidden**
- Given the provider times out on every retry
- When `run` calls the client
- Then `LLMTimeoutError` reaches the caller and the history is restored.

## 6. Dependencies

- Specs 02, 03, 07, 14. Spec 16 adds truncation on the same code path; spec 17 adds the log lines for these events.
- Libraries: standard library.

## 7. Data Model and Key Entities

`ToolResult.is_error` marks error observations (used by logging and by the transcript review).

## 8. Interface Contracts

Behavior of `Agent.run` extends spec 14:
- Returns `str` on a final answer.
- Raises `MaxIterationsError` at the limit; `LLMError` and `ConfigError` from below.
- Never raises `ToolError`.

## 9. Edge Cases and Error Handling

- `max_iterations=1` with a model that answers immediately: fine. With a tool request in the first reply: the request is executed, then `MaxIterationsError`.
- A tool result that is an empty string: stored as is (tools return explicit messages for empty cases, so this indicates a bug).
- A `ToolError` raised while the model asked for several tools: only the failing request becomes an error result.
- A `ToolError` message that is itself very long: truncated by spec 16.

## 10. Open Questions and Assumptions

- **Assumption**: the roadmap asks for the limit to raise after "reaching" it; this spec answers all pending requests first to keep the history valid, which the roadmap does not state.
- **Open**: whether the observation text should be prefixed `Error:` only when `is_error` is set (as here) or never; the model sees the same text either way.

## 11. Milestones

1. **M1** (1 h): iteration counter and `MaxIterationsError`.
2. **M2** (1.5 h): error boundary and error-to-text conversion.
3. **M3** (0.5 h): propagation rules.
4. **M4** (1.5 h): `tests/test_agent_guards.py`.
