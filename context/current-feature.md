# Current Feature

## Status

Not Started

## Goals

<!-- Run /feature load to load a feature spec -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- `documentation-and-closeout` (2026-12-19): Completed `README.md` (Usage, Safety model, `SANDBOX_DIR` and provider-data warnings, all required Known limits, 9 Notes entries; BOM preserved), synced `context/{project-overview,project-structure,code-build,coding-standards,ai-interaction}.md` with the final code, rewrote local git-ignored `.claude/` and `.agents/` `python-standards.md` and `code-scanner` definitions, updated `CLAUDE.md` and `AGENTS.md` (removed "Known stale docs"), ticked `context/specs/spec-roadmap.md` and resolved all 14 open questions, and verified clean hygiene and a fresh-clone run of all four gates (`865 passed, 35 skipped, 1 deselected`) (spec 23).
- `live-runs` (2026-12-19): Added opt-in `@pytest.mark.live` smoke test (`tests/test_live_llm.py`), throwaway folder builder (`scripts/live_setup.py`), merged-stream live runner (`scripts/run_live.py`), stdlib secrets/path scanner (`scripts/scan_transcripts.py`, UTF-16 BOM aware), and offline tests (`tests/test_live_setup.py`, `tests/test_run_live.py`, `tests/test_scan_transcripts.py`); saved 12 reviewed transcripts (`SC-01`–`SC-12`, `openai/gpt-oss-120b`, 0 scan findings) and findings in `docs/transcripts/`; confirmed junction and elevated symlink passes in `README.md`; confirmed default limits in `src/assistant/config.py`, `.env.example`, and `context/project-overview.md` (spec 22).
- `scenario-set` (2026-12-19): Documented scenarios `SC-01` to `SC-12` in `docs/scenarios.md` (with coverage map, exact refusal phrases, `SC-05` skip note, unit-test error coverage note, and `SC-08` open question), added typed scenario records in `tests/scenario_data.py`, and added `COVERED_BY`, 6 offline replay tests (`SC-01`, `SC-04`, `SC-05`, `SC-09`, `SC-11`, `SC-12`), and the heading/mapping consistency test in `tests/test_scenarios.py` (spec 21).
- `end-to-end-tests` (2026-12-19): Added `FakeLLM.remaining`, `RunResult`, and `run_scripted` (building `Settings` from `config.py` defaults without `.env`) in `tests/fakes.py`, two helper tests in `tests/test_fakes.py`, and 6 offline end-to-end tests in `tests/test_agent_e2e.py` covering list->read->rename, refused path recovery, missing file & rename clash, oversized file caps (default and agent-level), prompt injection containment, and default limits (spec 20).
- `cli` (2026-12-19): Added `src/assistant/cli.py` (`main`, exit-code constants, `_make_confirm_rename`, `stderr` logging setup, fixed error mapping, console encoding guard, single and interactive modes) and `src/assistant/__main__.py`, plus 41 offline tests in `tests/test_cli.py` (spec 19).
