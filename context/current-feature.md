# Current Feature

## Status

Not Started

## Goals

<!-- Run /feature load to load a feature spec -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- `cli` (2026-12-19): Added `src/assistant/cli.py` (`main`, exit-code constants, `_make_confirm_rename`, `stderr` logging setup, fixed error mapping, console encoding guard, single and interactive modes) and `src/assistant/__main__.py`, plus 41 offline tests in `tests/test_cli.py` (spec 19).
- `system-prompt` (2026-12-19): Added module constant `SYSTEM_PROMPT: str` (1,461 chars, plain ASCII imperative sentences) in `src/assistant/agent.py` covering sandbox role, tools, limits, relative paths, rename/decline rules, untrusted data, error handling, truncation disclosure, and clarification; added offline content and delivery tests in `tests/test_agent_prompt.py` (spec 18).
- `structured-logging` (2026-12-19): Added structured single-line logging and `_summarize_args` in `src/assistant/agent.py` (1-based `step`, `tool_call`, `refused_path`, `observation_truncated`, `llm_error`, `max_iterations_reached`), updated `rename_file` INFO format to `rename old='...' new='...'` in `src/assistant/tools/rename_file.py`, tightened `tests/test_rename_file.py`, and added offline `caplog` and no-leak tests in `tests/test_logging.py` (spec 17).
- `bounded-observations` (2026-12-19): Added `_TRUNCATION_MARKER` and pure helper `_truncate` in `src/assistant/agent.py` (applied once in `Agent._dispatch` to both success and `ToolError` observations, preserving `is_error` and leaving a spec 17 logging hook point) and added offline truncation tests in `tests/test_agent_truncation.py` (spec 16).
- `loop-guards` (2026-12-19): Added `Agent._dispatch` per-request `ToolError` boundary in `src/assistant/agent.py` (returning `ToolResult(..., content=f"Error: {exc}", is_error=True)` while preserving rollback for non-tool errors and keeping history intact on `MaxIterationsError`), replaced the two temporary spec 14 tests in `tests/test_agent_dispatch.py`, and added guard tests in `tests/test_agent_guards.py` (spec 15).
