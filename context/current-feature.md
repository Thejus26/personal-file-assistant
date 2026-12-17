# Current Feature

## Status
In Progress (code done, 4 gates green, 630 tests; not committed; live check showed the give-up problem is not solved, see `docs/trace-review.md` follow-up 6)

## Goals
Branch `fix/repeat-calls-and-prompt`. Follow-ups from `docs/trace-review.md` plus two live-run observations (stock-price and moon-distance questions):
- Tool-call WARNING log line carries the failure reason (for example `fetch failed: HTTP 403`), not only the exception class.
- System prompt: copy URLs from search results exactly (never build one), answer from snippets when they already contain the answer, stop and report after a few fruitless searches, cite pages as plain URLs without citation markers.
- Repeat-call guard: the same tool with the same arguments twice in one run is not executed again; the model gets an error observation telling it to change approach (history stays valid).
- CLI strips `【...】` citation markers from the printed answer (the trace keeps the raw text).
- All four quality gates pass; no real LLM or network in tests.

## Notes
- Failure reasons come from our own fixed messages in `fetch.py` / `search.py`, so they hold no secrets; they still go through `clean` and `safe_log`.
- The repeat guard lives in `Agent.run` (per-run state), not in the registry, because "same call in the same run" is loop knowledge.
- Out of scope: separate reasoning field (needs the provider response shape confirmed live), CI, new live traces.

## History
<!-- Append-only. Keep the 3-5 most recent completed features here; archive older ones to context/feature-history.md. -->
- **docs-closeout** (2026-12-17): Updated `README.md` with setup, CLI usage, and filled "Notes: what failed / what I learned"; synced `context/project-overview.md`, `context/project-structure.md`, and `context/current-feature.md`; verified all 4 quality gates (614 tests) and `git ls-files` hygiene.
- **live-traces** (2026-12-17): Ran all 3 questions in `docs/questions.md` live against `openai/gpt-oss-120b` (Groq free tier); 2 of 3 questions passed after the `Retry-After` (`487f8dc`) and `EmptyReplyError` (`1a18966`) fixes (`older-landmark`, `kerala-cities`), while `failure-path` hit `MAX_ITERATIONS=10`. Saved traces in `docs/traces/`, verified 0 secrets, documented findings in `docs/trace-review.md`, and updated `docs/questions.md`; all 4 quality gates passing (614 tests).
- **question-set** (2026-12-17): Added `docs/questions.md` (3 synthetic multi-hop questions: `kerala-cities`, `older-landmark`, `failure-path`), canned Tavily search JSON and HTML fixtures in `tests/fixtures/questions/`, and parametrized offline replay tests in `tests/test_questions.py`; all 4 quality gates passing (589 tests).
- **cli** (2026-12-17): Added `src/assistant/cli.py`, `src/assistant/__main__.py`, and 10 offline tests in `tests/test_cli.py` (single-question and interactive modes, `--trace`, `--save-trace`, `-v`/`-vv`, exit codes, secret-safe error formatting); all 4 quality gates passing (586 tests).
- **trace-rendering** (2026-12-17): Added `render_trace`, `trace_to_json`, and `save_trace` in `src/assistant/trace.py` (importing only `assistant.models` and stdlib) plus 11 offline tests in `tests/test_trace.py`; all 4 quality gates passing (535 tests).
