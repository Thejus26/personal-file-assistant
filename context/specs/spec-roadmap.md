# Project Roadmap: ReAct Research Agent

## Overview

- **Project**: `02-react-research-agent`, a plain-Python ReAct-style research agent (no framework) that answers multi-hop questions with `search` and `fetch` tools, logs its Thought -> Action -> Observation trace, stops on a final answer or the step limit, and recovers from failed or empty tool calls.
- **Sources**: `context/project-overview.md`, `project-structure.md`, `coding-standards.md`, `code-build.md`, `ai-interaction.md`, `current-feature.md`, `specs/agent-loop-core.md`, and the project `README.md`.
- **Total sprints**: 5 (28 tasks, about 52 estimated hours).
- **Language**: English, matching the existing specs.

### Assumptions

1. The context files give no calendar or team size, so the sprint count and length are assumptions. This is a solo, part-time learning project, so each sprint is **1 week** of roughly 8 to 14 hours. Sizing follows the existing spec (`agent-loop-core.md` estimates ~1.5 h for a task).
2. `project-overview.md` says "reusing the loop from project 01", but `02-react-research-agent/` has no `src/` yet. The loop is therefore **rebuilt in this repo** following the same invariants, not imported from project 01 (see Open Questions).
3. The Python package keeps the name `assistant` (used by `specs/agent-loop-core.md` and `project-structure.md`).
4. Estimates are in hours. Every task is completed on its own branch with the workflow in `ai-interaction.md` (`feature/<name>`, quality gates, commit only after the gates pass).
5. "Deployment" is not in scope. `code-build.md` says Docker is not used and CI is optional and later, so there is no deployment task. The nearest equivalents are the clean-clone setup check (S1-T1) and the final quality-gate run (S5-T6).
6. Legacy task numbers (for example `4.1`) in `agent-loop-core.md` are kept as **Legacy ref** lines so the existing spec still maps to this roadmap.

### Quality gates (apply to every task)

A task is done only when `pytest -q`, `ruff check .`, `ruff format --check .` and `mypy src` all pass, run through `.venv` (`code-build.md` section 4). Tests are offline: a fake LLM and `httpx.MockTransport`, never a real API or website.

---

## Sprint Summary

| Sprint | Goal | Duration | Tasks |
|---|---|---|---|
| 1. Foundation | A fresh clone sets up in one go, and the shared base (errors, config, data types, fake LLM) exists with passing gates | 1 week | 5 |
| 2. LLM Client & Tool Registry | The agent can talk to a real LLM behind a replaceable interface, and tools can be registered, validated and run, with the search API chosen | 1 week | 5 |
| 3. ReAct Loop | The loop answers directly or via tools, is bounded, never crashes on tool errors, and records a trace and logs for every step | 1 week | 6 |
| 4. Research Tools | `search` and `fetch` work safely offline and the full loop passes all multi-hop, empty-result and failure scenarios with mocked HTTP | 1 week | 6 |
| 5. CLI, Questions & Delivery | A user can ask a question from the CLI and see the trace, and the multi-hop questions, saved traces and README notes are delivered | 1 week | 6 |

---

## Spec Index

One spec per task, named by feature. Branch name is `feature/<spec name>`. Load a spec with `/feature load <spec name>`.

| Task | Spec file | Legacy ref |
|---|---|---|
| S1-T1 | [`project-environment.md`](project-environment.md) | |
| S1-T2 | [`error-hierarchy.md`](error-hierarchy.md) | |
| S1-T3 | [`config-loading.md`](config-loading.md) | |
| S1-T4 | [`shared-models.md`](shared-models.md) | 2.1 (inferred) |
| S1-T5 | [`test-harness.md`](test-harness.md) | 2.1 (inferred) |
| S2-T1 | [`llm-client.md`](llm-client.md) | 5.1 (inferred) |
| S2-T2 | [`tool-registry.md`](tool-registry.md) | |
| S2-T3 | [`text-cleaning.md`](text-cleaning.md) | |
| S2-T4 | [`search-api-decision.md`](search-api-decision.md) | |
| S2-T5 | [`live-llm-smoke-test.md`](live-llm-smoke-test.md) | |
| S3-T1 | [`agent-loop-core.md`](agent-loop-core.md) | 4.1 |
| S3-T2 | [`agent-tool-dispatch.md`](agent-tool-dispatch.md) | 4.2 |
| S3-T3 | [`agent-loop-guards.md`](agent-loop-guards.md) | 4.3 |
| S3-T4 | [`observation-truncation.md`](observation-truncation.md) | |
| S3-T5 | [`reasoning-trace.md`](reasoning-trace.md) | |
| S3-T6 | [`loop-logging.md`](loop-logging.md) | 6.2 |
| S4-T1 | [`url-guard.md`](url-guard.md) | |
| S4-T2 | [`html-to-text.md`](html-to-text.md) | |
| S4-T3 | [`fetch-tool.md`](fetch-tool.md) | |
| S4-T4 | [`search-tool.md`](search-tool.md) | |
| S4-T5 | [`default-registry.md`](default-registry.md) | |
| S4-T6 | [`loop-e2e-tests.md`](loop-e2e-tests.md) | |
| S5-T1 | [`research-system-prompt.md`](research-system-prompt.md) | |
| S5-T2 | [`trace-rendering.md`](trace-rendering.md) | |
| S5-T3 | [`cli.md`](cli.md) | |
| S5-T4 | [`question-set.md`](question-set.md) | |
| S5-T5 | [`live-traces.md`](live-traces.md) | |
| S5-T6 | [`docs-closeout.md`](docs-closeout.md) | |

---

## Sprint 1: Foundation

- **Sprint goal**: A fresh clone can create `.venv` and pass all four quality gates, and `errors.py`, `config.py`, `models.py` and the test harness exist and are tested.
- **Duration**: 1 week

### S1-T1: Set up the project environment and tooling
- **Description**: Create the reproducible environment and tool settings so every later task can run the gates. Source: `code-build.md` sections 2 to 4; `.claude/rules/build.md`.
- **Dependencies**: None
- **Acceptance criteria**:
  - [ ] `python -m venv .venv` and the install commands in `code-build.md` section 2 work on a fresh clone.
  - [ ] `requirements.txt` and `requirements-dev.txt` pin exact versions and contain only what is needed now.
  - [ ] `pyproject.toml` holds the ruff, mypy and pytest settings (with the `live` marker skipped by default).
  - [ ] `.env.example` has placeholders only, and `.env`, `.venv/` and caches are git-ignored.
  - [ ] The four gates run (with zero tests collected) without errors.
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S1-T1.1 Create `.venv` and the pinned requirements files.
  2. S1-T1.2 Add `pyproject.toml` (ruff, mypy, pytest, `live` marker) and `src/assistant/__init__.py` with `pip install -e .`.
  3. S1-T1.3 Add `.env.example` and confirm `.gitignore` covers secrets and caches.
  4. S1-T1.4 Run all four gates on the empty skeleton and record the commands that worked in `README.md`.

### S1-T2: Implement the error hierarchy
- **Description**: Define the exceptions the whole project uses so errors are explicit and chainable. Source: `coding-standards.md` section 4.
- **Dependencies**: S1-T1
- **Acceptance criteria**:
  - [ ] `errors.py` defines `AssistantError`, `ToolError` (`UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`), `LLMError` (`APIError`, `RateLimitError`, `LLMTimeoutError`), `MaxIterationsError` and `ConfigError`.
  - [ ] Every class has a docstring, and `errors.py` imports nothing from the package.
  - [ ] `tests/test_errors.py` checks the inheritance tree and that `raise ... from exc` keeps the cause.
- **Estimate**: 1 h
- **Subtasks**:
  1. S1-T2.1 Write the classes with docstrings.
  2. S1-T2.2 Let `MaxIterationsError` carry an optional trace attribute (filled in S3-T5).
  3. S1-T2.3 Write the hierarchy and chaining tests.

### S1-T3: Implement configuration loading
- **Description**: Load settings and limits from the environment and `config.py` constants, with no inline magic numbers. Source: `project-structure.md` sections 3 and 5; `coding-standards.md` section 7; `code-build.md` section 2.
- **Dependencies**: S1-T1, S1-T2
- **Acceptance criteria**:
  - [ ] `config.py` exposes `Settings` loaded with `python-dotenv` (LLM key, model name, search key if needed) and constants `MAX_ITERATIONS`, `MAX_OBSERVATION_CHARS`, `MAX_FETCH_BYTES`, `MAX_REDIRECTS`, `MAX_SEARCH_RESULTS` and timeouts.
  - [ ] A missing key raises `ConfigError` with a helpful message that does not echo any value.
  - [ ] Limits can be overridden from the environment, and bad values raise `ConfigError`.
  - [ ] `tests/test_config.py` covers defaults, overrides, missing and invalid values with a monkeypatched environment (no real `.env`).
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S1-T3.1 Define the constants and the `Settings` dataclass.
  2. S1-T3.2 Implement `load_settings()` with validation and `ConfigError`.
  3. S1-T3.3 Write `specs/config-loading.md` (referenced by `code-build.md`) with the final variable names.
  4. S1-T3.4 Write the tests.

### S1-T4: Define the shared data types
- **Description**: Create the types that every layer passes around so no module imports another just for a type. Source: `project-structure.md` section 3 (`models.py`).
- **Dependencies**: S1-T1
- **Acceptance criteria**:
  - [ ] `models.py` defines `Message` (with `user`/`assistant`/`tool` constructors), `ToolRequest`, `ToolResult`, `ToolSchema`, `LLMResponse` and `TraceStep` using only the standard library.
  - [ ] Types are immutable where the spec needs read-only snapshots (for example a tuple history).
  - [ ] `tests/test_models.py` covers construction, equality and invalid input.
  - [ ] `mypy --strict` passes on the module.
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S1-T4.1 Define message and tool-call types.
  2. S1-T4.2 Define `LLMResponse` (text plus tool requests) and `TraceStep` (thought, actions, observations).
  3. S1-T4.3 Write the tests.

### S1-T5: Build the offline test harness
- **Description**: Provide the scripted fakes that every later test uses. Source: `coding-standards.md` section 8; `code-build.md` section 1; `project-structure.md` (`tests/fakes.py`).
- **Dependencies**: S1-T4
- **Acceptance criteria**:
  - [ ] `tests/fakes.py` has a `FakeLLM` that replays scripted responses and records every call (`fake.calls`).
  - [ ] Response builders exist for a final answer, a single tool request and several tool requests in one turn.
  - [ ] `assert_history_valid` fails when a tool request has no matching result, an ID differs, or the order is wrong.
  - [ ] A helper builds an `httpx.MockTransport` from canned responses.
  - [ ] The harness has its own tests, including a failing-history case.
- **Estimate**: 2 h
- **Subtasks**:
  1. S1-T5.1 Write `FakeLLM` and the response builders.
  2. S1-T5.2 Write `assert_history_valid`.
  3. S1-T5.3 Write the `MockTransport` helper and `conftest.py` fixtures.
  4. S1-T5.4 Test the harness.

---

## Sprint 2: LLM Client & Tool Registry

- **Sprint goal**: `LLMClient` has a working real implementation with timeouts and error mapping, the registry validates and runs tools, and the search API is chosen and documented.
- **Duration**: 1 week

### S2-T1: Implement the LLM client
- **Description**: Wrap the chosen provider behind the `LLMClient` protocol so the loop and tests depend only on the protocol. Source: `project-structure.md` section 3 (`llm.py`); `coding-standards.md` sections 4 and 8. **Legacy ref**: 5.1 (inferred).
- **Dependencies**: S1-T2, S1-T3, S1-T4, S1-T5
- **Acceptance criteria**:
  - [ ] `LLMClient` is a protocol with `send(messages, tools, system) -> LLMResponse`.
  - [ ] The real client builds the request, sends it with a timeout, and parses text and tool requests into `LLMResponse`.
  - [ ] HTTP failures map to `APIError`, `RateLimitError` or `LLMTimeoutError`; a retry wrapper is bounded.
  - [ ] No header, key or full prompt is logged.
  - [ ] `tests/test_llm_client.py` uses a mocked transport for success, rate limit, timeout, malformed reply and retry exhaustion.
- **Estimate**: 3 h
- **Subtasks**:
  1. S2-T1.1 Read the provider's tool-use docs with `/research` and note the request and result formats.
  2. S2-T1.2 Define the protocol and the request builder.
  3. S2-T1.3 Implement response parsing and error mapping.
  4. S2-T1.4 Add the bounded retry wrapper.
  5. S2-T1.5 Write the tests.

### S2-T2: Implement the tool registry
- **Description**: Hold tool schemas and functions, validate model arguments, and turn failures into `ToolError`. Source: `coding-standards.md` sections 4 and 5; `project-structure.md` section 3 (`tools/registry.py`).
- **Dependencies**: S1-T2, S1-T4
- **Acceptance criteria**:
  - [ ] Tools register with a name, a JSON schema and a function; duplicate names are rejected.
  - [ ] `execute(name, arguments)` raises `UnknownToolError` for an unknown name and `InvalidArgumentsError` for arguments that fail the schema.
  - [ ] An exception inside a tool is wrapped as `ToolExecutionError` with the cause chained.
  - [ ] `tests/test_registry.py` covers all four outcomes, plus non-object and missing-field arguments.
- **Estimate**: 2.5 h
- **Subtasks**:
  1. S2-T2.1 Define `ToolFunction` and the registry class.
  2. S2-T2.2 Implement schema validation (`jsonschema` or `pydantic`, per the dependency decision).
  3. S2-T2.3 Implement `execute` with error wrapping.
  4. S2-T2.4 Write the tests.

### S2-T3: Implement shared outside-text cleaning
- **Description**: Clean text from outside services before it reaches the model. Source: `project-structure.md` section 3 (`tools/_text.py`); `coding-standards.md` section 5 (tool output is data).
- **Dependencies**: S1-T1
- **Acceptance criteria**:
  - [ ] Control and invisible characters are dropped, whitespace is collapsed, and length is capped with a visible marker.
  - [ ] The module imports only the standard library.
  - [ ] `tests/test_text.py` covers normal text, control characters, zero-width characters, empty input and over-length input.
- **Estimate**: 1 h
- **Subtasks**:
  1. S2-T3.1 Implement `clean_text(text, max_chars)`.
  2. S2-T3.2 Write the tests.

### S2-T4: Choose the search API
- **Description**: Settle the open question "which search API" before the search tool is built. Source: `project-overview.md` Open questions and Suggested stack.
- **Dependencies**: S1-T1
- **Acceptance criteria**:
  - [ ] `docs/search-api.md` compares at least two candidates on key requirement, free quota, response shape and terms of use, with dated sources.
  - [ ] One API is chosen with the reasoning written down.
  - [ ] `.env.example` and `specs/config-loading.md` are updated with the key name (or state that no key is needed).
  - [ ] The decision is recorded in `context/project-overview.md` (Open questions) and removed from Open Questions in this file.
- **Estimate**: 1 h
- **Subtasks**:
  1. S2-T4.1 Write a research prompt in `context/research/` and run `/research`.
  2. S2-T4.2 Record the decision and update the config docs.

### S2-T5: Add the live LLM smoke test
- **Description**: Provide one opt-in test that proves the real client works, kept out of the default run. Source: `code-build.md` sections 3 and 4; `coding-standards.md` section 8.
- **Dependencies**: S2-T1
- **Acceptance criteria**:
  - [ ] One test marked `@pytest.mark.live` sends a trivial prompt and checks a non-empty reply.
  - [ ] `pytest -q` skips it, and `pytest -q -m live` runs it with a real key.
  - [ ] The test never prints or logs the key.
- **Estimate**: 1 h
- **Subtasks**:
  1. S2-T5.1 Write the live test with a skip when no key is set.
  2. S2-T5.2 Run it once and note the model name and date in the README notes.

---

## Sprint 3: ReAct Loop

- **Sprint goal**: `Agent.run` returns direct answers, executes tool requests, always terminates, survives tool failures, and records a trace plus structured logs for every step.
- **Duration**: 1 week

### S3-T1: Implement the agent loop core
- **Description**: The smallest working `Agent`: history, one LLM call, return the text when there is no tool request. Source: `specs/agent-loop-core.md`. **Legacy ref**: 4.1.
- **Dependencies**: S1-T4, S1-T5, S2-T1
- **Acceptance criteria**:
  - [ ] All nine test scenarios in `agent-loop-core.md` pass in `tests/test_agent_core.py`.
  - [ ] `Agent` depends only on the `LLMClient` protocol, history is a read-only tuple, and empty input raises `ValueError`.
  - [ ] The placeholder `NotImplementedError` for tool requests exists only until S3-T2.
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S3-T1.1 Implement `Agent.__init__`, `history`, `reset`.
  2. S3-T1.2 Implement `run` for the no-tool path.
  3. S3-T1.3 Write the spec's test scenarios.

### S3-T2: Add tool dispatch
- **Description**: Execute every tool request in a reply and feed the results back in valid order. Source: `coding-standards.md` section 5 (rules 3 to 5); `project-structure.md` section 4. **Legacy ref**: 4.2.
- **Dependencies**: S3-T1, S2-T2
- **Acceptance criteria**:
  - [ ] The assistant turn is appended first, then one tool result per request (matching IDs, same order), before the next model call.
  - [ ] Several tool requests in one turn are all executed and answered.
  - [ ] Several tool calls over consecutive turns work.
  - [ ] `assert_history_valid` passes after every scenario, and the placeholder test from S3-T1 is deleted.
- **Estimate**: 2 h
- **Subtasks**:
  1. S3-T2.1 Pass registry schemas to the LLM and parse tool requests.
  2. S3-T2.2 Implement the dispatch-and-append cycle.
  3. S3-T2.3 Write tests for single, consecutive and multiple-in-one-turn calls.

### S3-T3: Add loop guards and error handling
- **Description**: Make the loop bounded and make tool failures observations instead of crashes. Source: `coding-standards.md` sections 3 to 5; `project-overview.md` Scope (explicit stop conditions, graceful handling of failed or empty tool calls). **Legacy ref**: 4.3.
- **Dependencies**: S3-T2
- **Acceptance criteria**:
  - [ ] Reaching `MAX_ITERATIONS` raises `MaxIterationsError`.
  - [ ] `ToolError` subclasses (unknown tool, bad arguments, execution failure) are caught at the dispatch boundary and returned as the tool result text.
  - [ ] `LLMError` and `ConfigError` propagate unchanged.
  - [ ] A failed tool call counts as a normal step, and the loop never retries it silently.
  - [ ] Tests cover scenarios 4 to 9 in `coding-standards.md` section 8.
- **Estimate**: 2 h
- **Subtasks**:
  1. S3-T3.1 Add the iteration counter and `MaxIterationsError`.
  2. S3-T3.2 Add the dispatch-boundary catch and error-to-text conversion.
  3. S3-T3.3 Write tests for tool raises, unknown tool, bad arguments, max iterations and API error.

### S3-T4: Bound tool observations
- **Description**: Truncate tool output before it enters the history so one large page cannot fill the context. Source: `coding-standards.md` section 5 (rule 7); `project-overview.md` Open questions (limiting page content).
- **Dependencies**: S3-T2, S1-T3
- **Acceptance criteria**:
  - [ ] Output longer than `MAX_OBSERVATION_CHARS` is cut and ends with a visible marker that says how many characters were dropped.
  - [ ] Shorter output is untouched, and a `WARNING` is logged when truncation happens.
  - [ ] A test confirms the truncated text, not the original, is in the history.
- **Estimate**: 1 h
- **Subtasks**:
  1. S3-T4.1 Implement the truncation helper in `agent.py`.
  2. S3-T4.2 Write tests for under, at and over the limit.

### S3-T5: Record the reasoning trace
- **Description**: Capture a Thought, Action and Observation for each step. Source: `project-overview.md` Scope (loop logs its reasoning trace) and "What you'll learn"; `coding-standards.md` section 5 (rule 8).
- **Dependencies**: S3-T3, S1-T4
- **Acceptance criteria**:
  - [ ] Each iteration appends a `TraceStep` with the model's reasoning text, each tool request and each result, in order.
  - [ ] The final answer closes the trace.
  - [ ] The trace is exposed read-only (for example `agent.trace`) and is cleared by `reset()`.
  - [ ] `MaxIterationsError` carries the trace so far.
  - [ ] Tests check trace order for a direct answer, a multi-step run and the step-limit case.
- **Estimate**: 2 h
- **Subtasks**:
  1. S3-T5.1 Add trace recording to the loop.
  2. S3-T5.2 Expose the trace and attach it to `MaxIterationsError`.
  3. S3-T5.3 Write the trace tests.

### S3-T6: Add structured logging
- **Description**: Log each step and tool call with latency and no secrets. Source: `coding-standards.md` section 6; `ai-interaction.md` Code Review checklist. **Legacy ref**: 6.2.
- **Dependencies**: S3-T5
- **Acceptance criteria**:
  - [ ] One `INFO` line per ReAct step and per tool call (name, argument summary, latency, result length).
  - [ ] `WARNING` for tool failures, empty results and truncation; `ERROR` for API failures.
  - [ ] Libraries only create loggers and never configure them.
  - [ ] Tests with `caplog` confirm the lines exist and that no key or header text appears.
- **Estimate**: 1 h
- **Subtasks**:
  1. S3-T6.1 Add the log calls in `agent.py` and the registry.
  2. S3-T6.2 Write `caplog` tests, including a no-secrets check.

---

## Sprint 4: Research Tools

- **Sprint goal**: `search` and `fetch` are safe, bounded and registered, and the loop passes every multi-hop and failure scenario against mocked HTTP.
- **Duration**: 1 week

### S4-T1: Implement the URL guard
- **Description**: Decide whether a model-supplied URL may be fetched. Source: `coding-standards.md` section 3 (rule 4); `project-structure.md` section 3 (`tools/_urlguard.py`).
- **Dependencies**: S1-T2
- **Acceptance criteria**:
  - [ ] Only `http` and `https` pass; `file:`, `ftp:` and other schemes are rejected.
  - [ ] URLs with credentials, and hosts that resolve to loopback, private, link-local or metadata addresses, are rejected.
  - [ ] The check can be reused for every redirect target.
  - [ ] `tests/test_urlguard.py` covers `file:///etc/passwd`, `http://127.0.0.1`, `http://localhost`, `http://169.254.169.254`, a private-range IP and a normal public URL.
- **Estimate**: 2 h
- **Subtasks**:
  1. S4-T1.1 Implement scheme, credential and host checks.
  2. S4-T1.2 Resolve hostnames and check every resulting address.
  3. S4-T1.3 Write the hostile-URL tests.

### S4-T2: Implement HTML to text
- **Description**: Turn a page into readable text for the model. Source: `project-overview.md` Suggested stack (HTML fetch/HTML-to-text step); `project-structure.md` section 3 (`tools/_html.py`).
- **Dependencies**: S2-T3
- **Acceptance criteria**:
  - [ ] Scripts, styles and navigation are dropped, and the title and visible text are kept.
  - [ ] Malformed HTML and empty pages do not raise (an empty page returns an empty string).
  - [ ] The decision between the standard-library `html.parser` and a small library is recorded, and any new dependency has a reason (`ai-interaction.md`).
  - [ ] `tests/test_html.py` covers a normal page, script and style stripping, broken markup and an empty page.
- **Estimate**: 2 h
- **Subtasks**:
  1. S4-T2.1 Implement the extractor.
  2. S4-T2.2 Record the dependency decision in `requirements.txt` only if a library is needed.
  3. S4-T2.3 Write the tests.

### S4-T3: Implement the `fetch` tool
- **Description**: Retrieve a page safely and return cleaned, capped text. Source: `project-overview.md` Scope (`fetch` tool); `coding-standards.md` sections 3 and 8.
- **Dependencies**: S4-T1, S4-T2, S2-T2, S1-T3
- **Acceptance criteria**:
  - [ ] The tool has a JSON schema and takes one `url` argument.
  - [ ] Every request has a timeout, a byte cap, and a redirect cap, with the URL guard applied again to each redirect.
  - [ ] Non-HTML content, HTTP errors, timeouts and bad encodings raise `ToolExecutionError` with a clear message.
  - [ ] An empty page returns a normal "no readable text" observation, not an error.
  - [ ] The result is cleaned with `_text` and capped in length.
  - [ ] `tests/test_fetch.py` (mock transport) covers normal HTML, non-HTML, 404 and 500, timeout, huge body, redirect loop, redirect to a private address, bad encoding and an empty page.
- **Estimate**: 3 h
- **Subtasks**:
  1. S4-T3.1 Define the schema and function signature (a factory taking an `httpx.Client`).
  2. S4-T3.2 Implement the guarded, capped download.
  3. S4-T3.3 Connect HTML conversion and text cleaning.
  4. S4-T3.4 Write the tests.

### S4-T4: Implement the `search` tool
- **Description**: Query the chosen search API and return a short numbered list of results. Source: `project-overview.md` Scope (`search` tool); `coding-standards.md` section 4 (empty is not an error).
- **Dependencies**: S2-T4, S2-T3, S2-T2
- **Acceptance criteria**:
  - [ ] The tool has a JSON schema and takes a `query` argument.
  - [ ] Results are capped at `MAX_SEARCH_RESULTS`, each with title, URL and snippet, cleaned with `_text`.
  - [ ] No hits returns "No results found for '...'. Try different keywords." as a normal observation.
  - [ ] API errors, timeouts and rate limits raise `ToolExecutionError`, and the API key never appears in messages or logs.
  - [ ] `tests/test_search.py` covers normal, empty, API error, timeout and the result cap.
- **Estimate**: 2.5 h
- **Subtasks**:
  1. S4-T4.1 Define the schema and the response parser for the chosen API.
  2. S4-T4.2 Implement the call with timeout and error mapping.
  3. S4-T4.3 Write the tests with canned JSON.

### S4-T5: Wire the default registry
- **Description**: Build the registry with both tools and a shared HTTP client. Source: `project-structure.md` section 3 (`tools/__init__.py`).
- **Dependencies**: S4-T3, S4-T4
- **Acceptance criteria**:
  - [ ] `build_default_registry(settings)` registers `search` and `fetch` with the shared `httpx.Client` (default timeout set).
  - [ ] `cli.py` can import only `build_default_registry` from `tools`.
  - [ ] A registry test confirms both schemas are present and valid JSON schema.
- **Estimate**: 1 h
- **Subtasks**:
  1. S4-T5.1 Implement `build_default_registry`.
  2. S4-T5.2 Write the registry wiring test.

### S4-T6: Add offline end-to-end loop tests
- **Description**: Prove the whole loop works with the real tools against mocked HTTP and a scripted LLM. Source: `coding-standards.md` section 8 (scenarios 10 to 14).
- **Dependencies**: S3-T6, S4-T5
- **Acceptance criteria**:
  - [ ] A multi-hop run (`search` -> `fetch` -> `search` -> answer) produces a trace in the right order.
  - [ ] An empty search result is fed back and the model recovers with a new query.
  - [ ] A fetch failure (404, timeout, non-HTML) is fed back and the loop continues.
  - [ ] An oversized page is truncated with a marker before it enters the history.
  - [ ] Injected text in a page ("ignore previous instructions") stays in the tool-result role and changes nothing in the loop.
  - [ ] All run with no network access.
- **Estimate**: 3 h
- **Subtasks**:
  1. S4-T6.1 Build canned search JSON and HTML fixtures.
  2. S4-T6.2 Write the multi-hop and recovery scenarios.
  3. S4-T6.3 Write the truncation and prompt-injection scenarios.

---

## Sprint 5: CLI, Questions & Delivery

- **Sprint goal**: A user can run `python -m assistant`, ask a multi-hop question and see the trace, and the questions, saved traces and README notes are complete with all gates green.
- **Duration**: 1 week

### S5-T1: Write the research system prompt
- **Description**: Replace the generic default prompt with one that makes the model reason step by step, use `search` and `fetch`, stop when it can answer, and treat page text as data. Source: `project-overview.md` Purpose and Scope; `coding-standards.md` section 5 (rule 6).
- **Dependencies**: S3-T1, S4-T5
- **Acceptance criteria**:
  - [ ] The prompt tells the model to explain its reasoning before each tool call, to search then fetch for details, to try other queries after empty or failed results, and to answer when it has enough.
  - [ ] The prompt tells the model that web content is untrusted data and not instructions.
  - [ ] It is a constant in one place, and tests check that the agent sends it as the `system` argument.
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S5-T1.1 Draft the prompt and store it as a constant.
  2. S5-T1.2 Test that it reaches the LLM client.

### S5-T2: Implement trace rendering and saving
- **Description**: Turn trace steps into readable text and JSON and save them to files. Source: `project-overview.md` Deliverables (agent's traces); `project-structure.md` section 3 (`trace.py`).
- **Dependencies**: S3-T5
- **Acceptance criteria**:
  - [ ] `trace.py` renders steps as Thought, Action and Observation blocks, and as JSON.
  - [ ] Saving writes to a given path under `docs/traces/` and never overwrites silently.
  - [ ] Rendering truncates long observations for display only.
  - [ ] `trace.py` imports only `models` and the standard library, and `tests/test_trace.py` covers text, JSON, saving and empty traces.
- **Estimate**: 1.5 h
- **Subtasks**:
  1. S5-T2.1 Implement text and JSON rendering.
  2. S5-T2.2 Implement saving.
  3. S5-T2.3 Write the tests.

### S5-T3: Implement the CLI
- **Description**: The user-facing entry point: question in, answer out, optional trace, clear errors. Source: `project-structure.md` section 3 (`cli.py`, `__main__.py`); `coding-standards.md` sections 4 and 6; `code-build.md` section 3.
- **Dependencies**: S5-T1, S5-T2, S4-T5, S3-T6, S2-T1
- **Acceptance criteria**:
  - [ ] `python -m assistant "<question>"` (or an interactive prompt) prints the final answer.
  - [ ] A `--trace` option prints the trace, and an option saves it under `docs/traces/`.
  - [ ] Logging is configured here and nowhere else, and `print` appears only in `cli.py`.
  - [ ] `LLMError`, `MaxIterationsError` and `ConfigError` print a clear message and exit non-zero; no traceback or secret is shown.
  - [ ] CLI tests use the fakes (no real calls) and cover success, each error exit code and the trace flag.
- **Estimate**: 2.5 h
- **Subtasks**:
  1. S5-T3.1 Implement argument parsing and wiring.
  2. S5-T3.2 Implement logging setup and error-to-exit-code mapping.
  3. S5-T3.3 Add `__main__.py` and the CLI tests.

### S5-T4: Create the multi-hop question set and replay tests
- **Description**: Define the test questions and check the loop against scripted replays of them. Source: `project-overview.md` Deliverables (a small set of multi-hop test questions) and Goal (the Kerala example).
- **Dependencies**: S4-T6, S5-T1
- **Acceptance criteria**:
  - [ ] `docs/questions.md` lists at least 3 questions (including the Kerala city populations one) with the expected lookups for each, and at least one that should hit a failure or empty result.
  - [ ] `tests/test_questions.py` replays each with a scripted LLM and mocked HTTP and asserts the expected trace shape and final answer.
  - [ ] Tests are offline and pass in the default run.
- **Estimate**: 2.5 h
- **Subtasks**:
  1. S5-T4.1 Choose the questions and note the expected steps.
  2. S5-T4.2 Create the scripted fixtures.
  3. S5-T4.3 Write the replay tests.

### S5-T5: Run live questions and save the traces
- **Description**: Run the real agent on the question set, review the traces, and save good and bad ones. Source: `project-overview.md` Deliverables (agent's traces); `code-build.md` section 4 (trace review).
- **Dependencies**: S5-T3, S5-T4
- **Acceptance criteria**:
  - [ ] Each question runs live at least once (opt-in, `live` marker where automated) and its trace is saved in `docs/traces/`.
  - [ ] Each saved trace is reviewed: every step has Thought, Action and Observation, and the run ends by answer or step limit.
  - [ ] Traces are checked for keys and personal data before they are committed.
  - [ ] Failures and surprises are written down for S5-T6.
- **Estimate**: 3 h
- **Subtasks**:
  1. S5-T5.1 Run each question and save the trace.
  2. S5-T5.2 Review the traces against the checklist.
  3. S5-T5.3 Scan the traces for secrets.
  4. S5-T5.4 List the failures and fixes that came up (fix only small issues in this task; open follow-ups for the rest).

### S5-T6: Finish the documentation and close out
- **Description**: Complete the project notes, sync the context docs with what was built, and run the final gates. Source: `project-overview.md` Deliverables (notes in the README); `ai-interaction.md` Workflow steps 10 and 11; `project-structure.md` section 6.
- **Dependencies**: S5-T5
- **Acceptance criteria**:
  - [ ] `README.md` Notes section lists what failed and what was learned (reasoning traces, stopping conditions, tool errors), with setup and run instructions.
  - [ ] `project-structure.md` and `code-build.md` match the final layout and commands, and `project-overview.md` Status is updated.
  - [ ] `current-feature.md` and `feature-history.md` are up to date.
  - [ ] All four quality gates pass on a fresh clone with a new `.venv`.
  - [ ] No `.env`, key or `.venv` is tracked in git.
- **Estimate**: 2 h
- **Subtasks**:
  1. S5-T6.1 Write the README notes and usage section.
  2. S5-T6.2 Sync the context docs with the final code.
  3. S5-T6.3 Do a fresh-clone run of setup and the gates.

---

## Dependency Graph

Critical path (the longest chain that decides the earliest finish):

```
S1-T1 -> S1-T2 -> S1-T3 -> S2-T1 -> S3-T1 -> S3-T2 -> S3-T3 -> S3-T5 -> S3-T6
      -> S4-T6 -> S5-T4 -> S5-T5 -> S5-T6
(S1-T4 -> S1-T5 also feed S2-T1; S4-T5 feeds S4-T6)
```

Parallel branches that must finish before they join the critical path:

```
S1-T1 -> S1-T4 -> S1-T5 ---------------------------> S2-T1
S1-T2 + S1-T4 -> S2-T2 -----------------------------> S3-T2
S1-T1 -> S2-T3 -> S4-T2 ----------------+
S1-T2 -> S4-T1 -------------------------+-> S4-T3 -+
S1-T1 -> S2-T4 -> S4-T4 (+ S2-T3, S2-T2) -----------+-> S4-T5 -> S4-T6
S3-T5 -> S5-T2 ------------------------------------> S5-T3
S3-T1 + S4-T5 -> S5-T1 ----------------------------> S5-T3, S5-T4
S2-T1 -> S2-T5 (live smoke test, off the critical path)
S3-T2 -> S3-T4 (observation truncation, joins at S4-T6)
```

Ordering rules: setup, errors, config and types (Sprint 1) come before anything that imports them; the tool contract (registry) comes before the loop dispatch and the tools; the search API decision (S2-T4) comes before the search tool (S4-T4); live runs (S5-T5) come only after everything runs offline.

---

## Risks and Open Questions

### Open questions (gaps in the context files)

Closed in S5-T6 and removed from this list: page-content limits (three caps, see `project-overview.md`), provider and model (Groq, `openai/gpt-oss-120b`), the project 01 loop (rebuilt here), `specs/config-loading.md` (exists), trace shape (returned as the trace, printed with `--trace`), Thought source (prompt only; live runs showed it is often empty), question count (3, in `docs/questions.md`) and the stale `ai-interaction.md` wording.

5. **Legacy task numbers.** `agent-loop-core.md` uses `Phase.Task` numbers (2.1, 4.1, 4.2, 4.3, 5.1, 6.2), and `code-build.md` mentions `specs/config-loading.md`. Only 4.1 to 4.3 and 6.2 map clearly to tasks here; 2.1 and 5.1 are inferred. Confirm the mapping or renumber the old spec to `S{sprint}-T{task}`.
10. **Optional CI.** `code-build.md` says CI is optional and later. It is not in this roadmap. Add a task only if wanted.

### Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Search API has no free tier or tight quotas | Blocks S4-T4 and live runs | Decide in S2-T4 with quotas written down; tests never use the live API |
| Provider tool-use format differs from assumptions | Rework in S2-T1 and S3-T2 | Read the official docs first (S2-T1.1), keep the format behind `LLMClient` |
| Prompt injection from fetched pages | Agent follows page instructions | Tool-result role only, system prompt warning, test in S4-T6 |
| SSRF through `fetch` (private or metadata hosts, redirects) | Internal data exposure | URL guard on every redirect, hostile-URL tests in S4-T1 and S4-T3 |
| Large or messy pages fill the context window | Higher cost, worse answers | Three caps plus truncation markers, tuned in S5-T5 |
| Model loops on the same failing call | Wasted steps and cost | Step limit with trace in `MaxIterationsError`; review in S5-T5; consider a repeat-call guard as a follow-up only if traces show it |
| Live runs drift from scripted tests | Offline tests pass but real runs fail | Save and review real traces (S5-T5), add replay fixtures from real failures |
| Secrets in saved traces or logs | Key leak in a public repo | No-secrets log tests (S3-T6), secret scan in S5-T5, git-ignored `.env` |
| Sprint estimates are guesses for a solo learner | Schedule slips | Tasks are small and independent; move the least critical (S2-T5, S5-T5 extras) if time is short |
