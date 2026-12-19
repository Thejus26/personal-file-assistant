# Current Feature

## Status

Not Started

## Goals

<!-- Run /feature load to load a feature spec -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- `bounded-observations` (2026-12-19): Added `_TRUNCATION_MARKER` and pure helper `_truncate` in `src/assistant/agent.py` (applied once in `Agent._dispatch` to both success and `ToolError` observations, preserving `is_error` and leaving a spec 17 logging hook point) and added offline truncation tests in `tests/test_agent_truncation.py` (spec 16).
- `loop-guards` (2026-12-19): Added `Agent._dispatch` per-request `ToolError` boundary in `src/assistant/agent.py` (returning `ToolResult(..., content=f"Error: {exc}", is_error=True)` while preserving rollback for non-tool errors and keeping history intact on `MaxIterationsError`), replaced the two temporary spec 14 tests in `tests/test_agent_dispatch.py`, and added guard tests in `tests/test_agent_guards.py` (spec 15).
- `agent-loop-core` (2026-12-19): Added `Agent` in `src/assistant/agent.py` (bounded loop, immutable `history`, `reset`, `LLMError` rollback, sequential tool dispatch, hook points for specs 15–17), added `build_echo_registry` in `tests/helpers.py`, and added offline unit/dispatch/real-tools tests in `tests/test_agent_core.py` and `tests/test_agent_dispatch.py` (spec 14).
- `llm-client` (2026-12-19): Added `LLMClient` protocol, `GroqLLMClient`, and `build_llm_client` in `src/assistant/llm.py` (`httpx==0.29.0`, bounded 5 MB reads, timeouts, retries with `Retry-After` capping, secret-safe errors/logs), documented Groq `openai/gpt-oss-*` format in `docs/llm-provider.md`, updated `.env.example`, and added offline `MockTransport` tests in `tests/test_llm_client.py` (spec 13).
- `default-registry` (2026-12-17): Added `build_default_registry` and re-exported `ConfirmRename` in `src/assistant/tools/__init__.py`, added offline wiring and least-privilege static-scan tests in `tests/test_default_registry.py`, and updated `context/project-structure.md` (spec 12).
