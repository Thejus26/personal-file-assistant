# 17. Structured Logging

- **Roadmap source**: `spec-roadmap.md`, Sprint 4 > Task 4.5 (subtasks 4.5.1 to 4.5.2)
- **Branch**: `feature/structured-logging`
- **Estimate**: 3 h
- **Status**: Not started

## 1. Overview

Adds the log lines that make the agent's behavior visible: one line per loop step and per tool call, with latency and outcome, and special attention to refused paths. Logs never contain file contents, keys or absolute host paths.

Business value: when a rename goes wrong or an escape is attempted, the log shows what the model asked and what the guard did. This is also how the live runs (spec 22) are reviewed.

Relation to the roadmap: last task of Sprint 4.

## 2. Goals and Non-Goals

**Goals**
- Consistent, parseable, single-line log messages.
- Levels that separate normal operation, failures and suspicious activity.
- Proof (tests) that sensitive data never appears.

**Non-goals**
- Configuring handlers or formats (only `cli.py` does that, spec 19).
- Saving transcripts or traces to files.

## 3. Functional Requirements

1. `agent.py` and the tool modules create loggers with `logging.getLogger(__name__)` and never call `basicConfig`, add handlers or set levels.
2. After each LLM reply, the agent logs at `INFO`: `step=<n> requested_tools=<comma-separated names or none>`.
3. After each tool execution, the agent logs at `INFO` for success: `tool_call name=<name> args=<summary> duration_ms=<int> ok=true result_chars=<int>`.
4. For a failed tool call the same line is logged at `WARNING` with `ok=false error_type=<exception class name>`. For a `SandboxError` the level is `WARNING` and the line starts with `refused_path` instead of `tool_call`, so refused paths are easy to find.
5. `<summary>` for arguments lists each key with its value when the value is a string, formatted `key='value'`, each value passed through `safe_log_text(value, 60)`. Non-string values are shown as their type name. The argument summary is cut to 160 characters.
6. When an observation is truncated (spec 16), the agent logs at `WARNING`: `observation_truncated name=<name> removed_chars=<int>`.
7. When an `LLMError` occurs, the agent logs at `ERROR`: `llm_error type=<class name>` and re-raises. It does not log the exception message or any request data.
8. `MaxIterationsError` is logged at `WARNING` as `max_iterations_reached iterations=<n>` before it is raised.
9. `rename_file` logs `INFO` `rename old=<display> new=<display>` (spec 11); no other tool logs at `INFO`.
10. Nothing in `agent.py`, `registry.py` or the tools logs the observation text, file text, history messages, the system prompt, API keys, headers or any absolute path of the sandbox.
11. Durations are measured with `time.perf_counter`.
12. `tests/test_logging.py` uses `caplog` and the `sandbox` fixture and asserts: the expected lines and levels for a successful run; a `refused_path` warning for `../secret.txt`; a warning for a missing file; a truncation warning; an `ERROR` for an LLM failure; that no record contains the fake API key `test-key`, the string `TOP SECRET`, the file text of any sample file, the absolute path of `tmp_path`, or a newline inside a message; and that a file name containing a newline is logged on one line.

## 4. Non-Functional Requirements

- **Privacy**: logs may be shared in a bug report; they must be safe to share.
- **Overhead**: logging adds under 1 ms per tool call at `INFO`.
- **Format stability**: field names (`step`, `tool_call`, `refused_path`, `name`, `args`, `duration_ms`, `ok`, `result_chars`, `error_type`) are fixed so transcripts and tests can rely on them.

## 5. User Stories

**US-1: Follow a run**
- Given a run that lists, reads and renames a file with `-v` enabled
- When the developer reads stderr
- Then there is one `step` line per model reply and one `tool_call` line per tool.

**US-2: Spot an escape attempt**
- Given the model asked for `../secret.txt`
- When the guard refuses
- Then a `WARNING` line starting with `refused_path` shows the tool name and the requested path.

**US-3: Safe to share**
- Given any run
- When the log is searched for file contents, the API key or the sandbox's absolute path
- Then none is found.

## 6. Dependencies

- Specs 08 (`safe_log_text`), 11 (rename log line), 14, 15, 16.
- Libraries: standard library (`logging`, `time`).

## 7. Data Model and Key Entities

No entities. Logger names: `assistant.agent`, `assistant.tools.registry`, `assistant.tools.rename_file`, `assistant.llm`.

## 8. Interface Contracts

Log line grammar (space-separated `key=value`; values containing spaces are single-quoted):

```
INFO  step=2 requested_tools=read_file
INFO  tool_call name=read_file args=path='notes.txt' duration_ms=3 ok=true result_chars=412
WARNING refused_path name=read_file args=path='../secret.txt' duration_ms=0 ok=false error_type=SandboxError
```

## 9. Edge Cases and Error Handling

- A model-supplied argument value containing quotes or control characters: sanitized by `safe_log_text`; quotes are kept as is.
- A tool name that is very long or unknown: sanitized and cut like arguments.
- Logging inside a `finally` block must not mask the original exception.
- If `args` is a string (invalid arguments), the summary is `args=<invalid>`.
- When logging is disabled, the code still works (no side effects on behavior).

## 10. Open Questions and Assumptions

- **Assumption**: logging the model-supplied relative path is acceptable because it is not host data; if the model supplies an absolute path (for example `C:\Windows\win.ini`), that string is logged as the model wrote it, so an attempt is visible.
- **Open**: whether log lines should be JSON for easier parsing. The sources say only "log one line per step" and use the `logging` module.

## 11. Milestones

1. **M1** (1.5 h): log calls in the agent and registry.
2. **M2** (1.5 h): `tests/test_logging.py` including the no-leak assertions.
