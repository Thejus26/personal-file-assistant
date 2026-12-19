# Feature History

Older completed feature entries archived from `context/current-feature.md`.

- `agent-loop-core` (2026-12-19): Added `Agent` in `src/assistant/agent.py` (bounded loop, immutable `history`, `reset`, `LLMError` rollback, sequential tool dispatch, hook points for specs 15–17), added `build_echo_registry` in `tests/helpers.py`, and added offline unit/dispatch/real-tools tests in `tests/test_agent_core.py` and `tests/test_agent_dispatch.py` (spec 14).
- `llm-client` (2026-12-19): Added `LLMClient` protocol, `GroqLLMClient`, and `build_llm_client` in `src/assistant/llm.py` (`httpx==0.29.0`, bounded 5 MB reads, timeouts, retries with `Retry-After` capping, secret-safe errors/logs), documented Groq `openai/gpt-oss-*` format in `docs/llm-provider.md`, updated `.env.example`, and added offline `MockTransport` tests in `tests/test_llm_client.py` (spec 13).
- `default-registry` (2026-12-17): Added `build_default_registry` and re-exported `ConfirmRename` in `src/assistant/tools/__init__.py`, added offline wiring and least-privilege static-scan tests in `tests/test_default_registry.py`, and updated `context/project-structure.md` (spec 12).
- `rename-file-tool` (2026-12-17): Added `build_rename_file_tool` and `ConfirmRename` in `src/assistant/tools/rename_file.py`, offline tests in `tests/test_rename_file.py`, recorded confirmation decision in `context/project-overview.md` and `context/project-structure.md`, and documented clash race in `README.md` (spec 11).
- `read-file-tool` (2026-12-17): Added `build_read_file_tool` in `src/assistant/tools/read_file.py`, offline tests in `tests/test_read_file.py`, and recorded file-type decision in `context/project-overview.md` (spec 10).
- `list-files-tool` (2026-12-17): Added `build_list_files_tool` in `src/assistant/tools/list_files.py` and offline tests in `tests/test_list_files.py` (spec 09).
