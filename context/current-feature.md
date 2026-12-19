# Current Feature

## Status

Not Started

## Goals

<!-- Run /feature load to load a feature spec -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- `live-runs` (2026-12-19): Added opt-in `@pytest.mark.live` smoke test (`tests/test_live_llm.py`), throwaway folder builder (`scripts/live_setup.py`), merged-stream live runner (`scripts/run_live.py`), stdlib secrets/path scanner (`scripts/scan_transcripts.py`, UTF-16 BOM aware), and offline tests (`tests/test_live_setup.py`, `tests/test_run_live.py`, `tests/test_scan_transcripts.py`); saved 12 reviewed transcripts (`SC-01`–`SC-12`, `openai/gpt-oss-120b`, 0 scan findings) and findings in `docs/transcripts/`; confirmed junction and elevated symlink passes in `README.md`; confirmed default limits in `src/assistant/config.py`, `.env.example`, and `context/project-overview.md` (spec 22).
- `scenario-set` (2026-12-19): Documented scenarios `SC-01` to `SC-12` in `docs/scenarios.md` (with coverage map, exact refusal phrases, `SC-05` skip note, unit-test error coverage note, and `SC-08` open question), added typed scenario records in `tests/scenario_data.py`, and added `COVERED_BY`, 6 offline replay tests (`SC-01`, `SC-04`, `SC-05`, `SC-09`, `SC-11`, `SC-12`), and the heading/mapping consistency test in `tests/test_scenarios.py` (spec 21).
- `end-to-end-tests` (2026-12-19): Added `FakeLLM.remaining`, `RunResult`, and `run_scripted` (building `Settings` from `config.py` defaults without `.env`) in `tests/fakes.py`, two helper tests in `tests/test_fakes.py`, and 6 offline end-to-end tests in `tests/test_agent_e2e.py` covering list->read->rename, refused path recovery, missing file & rename clash, oversized file caps (default and agent-level), prompt injection containment, and default limits (spec 20).
- `cli` (2026-12-19): Added `src/assistant/cli.py` (`main`, exit-code constants, `_make_confirm_rename`, `stderr` logging setup, fixed error mapping, console encoding guard, single and interactive modes) and `src/assistant/__main__.py`, plus 41 offline tests in `tests/test_cli.py` (spec 19).
- `system-prompt` (2026-12-19): Added module constant `SYSTEM_PROMPT: str` (1,461 chars, plain ASCII imperative sentences) in `src/assistant/agent.py` covering sandbox role, tools, limits, relative paths, rename/decline rules, untrusted data, error handling, truncation disclosure, and clarification; added offline content and delivery tests in `tests/test_agent_prompt.py` (spec 18).
