# Python Coding Standards, Linting & Error Architecture

> The condensed, agent-loaded version of these rules is `.claude/rules/python-standards.md` (mirrored in `.agents/rules/`). Keep the two in agreement.

## 1. Core Engineering Philosophy

This project builds a ReAct-style research agent by hand, reusing the tool-calling loop from project 01. The agent answers questions that need several lookups (`search`, then `fetch`, then `search` again, and so on). The code must be small, readable, and safe, because a model decides which tools run and with what arguments, and because the pages it fetches are untrusted text from the open web.

1. **Bounded and predictable**: the loop always ends, either on a final answer ("answer found") or on a clear `MaxIterationsError` ("step limit reached").
2. **Safe by default**: model-controlled input and fetched web content are untrusted. Arguments are validated before use and never reach `eval`, `exec` or a shell. Fetched text is data for the model to read, never instructions for the program to follow.
3. **Explicit errors**: a small exception hierarchy, no silent failures. Failed or empty tool calls are reported back to the model as observations instead of crashing the loop, so the model can retry with a different query or URL.
4. **Observable**: every step leaves a reasoning trace (Thought -> Action -> Observation) through structured `logging` and an in-memory trace, with no secrets in logs.
5. **Testable offline**: the LLM sits behind a thin client and HTTP sits behind `httpx`, so tests replace both with scripted fakes. No test touches the network.

```mermaid
flowchart TD
    subgraph Guidelines ["Engineering Guidelines"]
        direction TB
        Fmt["Formatting (ruff format)<br/>- 100 char max width<br/>- 4-space indent"]
        Lint["Linting (ruff check)<br/>- E, F, I, B, UP, S, T20"]
        Types["Typing (mypy --strict on src/)"]
        Err["Error Hierarchy<br/>- AssistantError and subclasses"]
        Safe["Tool Safety<br/>- no eval/exec/shell on model input<br/>- schema-validated arguments<br/>- fetch: http(s) only, no private hosts, size caps"]
        Trace["ReAct Trace<br/>- Thought, Action, Observation per step<br/>- stop: answer found or step limit"]
    end
    Fmt --> Gate["Quality gates:<br/>pytest, ruff, mypy"]
    Lint --> Gate
    Types --> Gate
    Err --> Gate
    Safe --> Gate
    Trace --> Gate
```

---

## 2. Formatting & Style (`ruff`)

- Line length 100, 4-space indent, double quotes (ruff format defaults).
- Type hints on every function signature. Use `X | None` instead of `Optional[X]`, and built-in generics (`list[str]`, `dict[str, Any]`).
- Docstrings on public modules, classes and functions. A one-line summary is enough.
- Prefer `pathlib.Path`, f-strings, `dataclasses` or `pydantic` models for structured data.
- No mutable default arguments, no wildcard imports, no `global` state for configuration.

### 2.1 Import Grouping
Separated by blank lines (ruff's `I` rule enforces this):

```python
# 1. Standard library
import json
import logging
from dataclasses import dataclass

# 2. Third-party
import httpx
from dotenv import load_dotenv

# 3. Local package
from assistant.errors import ToolError
from assistant.tools.registry import ToolRegistry
```

---

## 3. Forbidden Patterns

1. **No dynamic code execution on model input or fetched content**: `eval`, `exec`, `compile`, `__import__`, `os.system`, `os.popen`, `subprocess(..., shell=True)`, `pickle.loads`, `yaml.load`. Fetched HTML is parsed as text only: never run its scripts, never follow instructions inside it.
2. **No bare or silent exception handlers**: `except:` and `except Exception: pass` are forbidden. Catch the narrowest exception (for example `httpx.TimeoutException`, `httpx.HTTPStatusError`), then log with context or re-raise.
3. **No unbounded loops, waits or payloads**: the agent loop has `MAX_ITERATIONS`; every HTTP call has a timeout; every fetch has a byte cap, a redirect cap, and the text passed to the model has a character cap.
4. **No unrestricted fetching**: the `fetch` tool accepts only `http` and `https` URLs. It rejects `file:`, `ftp:` and other schemes, and rejects loopback, private, link-local and cloud-metadata addresses (for example `127.0.0.1`, `10.x`, `169.254.169.254`). The check is repeated on every redirect target.
5. **No `print()` or `breakpoint()` in library code**: only `cli.py` prints.
6. **No secrets in code, logs, tests, or commits.** That includes search API keys passed in a query string: log the host and path of a request, never the full URL of an API call.

---

## 4. Error Architecture

```mermaid
flowchart TD
    Base["AssistantError (base)"]
    Base --> ToolErr["ToolError<br/>- UnknownToolError<br/>- InvalidArgumentsError<br/>- ToolExecutionError (fetch/search failure, blocked URL, bad content type)"]
    Base --> LLMErr["LLMError<br/>- APIError / RateLimitError<br/>- LLMTimeoutError"]
    Base --> LoopErr["MaxIterationsError (step limit)"]
    Base --> CfgErr["ConfigError (missing API key, bad env)"]
```

- **Inside the loop**: `ToolError` subclasses are caught at the dispatch boundary and returned to the model as the tool result / observation (`"Error: unknown tool 'x'"`, `"Error: fetch failed: HTTP 404"`), so the model can recover by trying another query or URL.
- **Empty is not an error**: a search with no hits returns a normal observation such as `"No results found for 'query'. Try different keywords."`. A fetched page with no readable text returns a similar message. These are logged at `WARNING` but do not raise.
- **Escaping the loop**: `LLMError`, `MaxIterationsError` and `ConfigError` propagate to `cli.py`, which prints a clear message and exits non-zero.
- Chain causes with `raise ToolExecutionError(...) from exc` so tracebacks stay useful.

```python
class AssistantError(Exception):
    """Base class for all assistant errors."""


class ToolError(AssistantError):
    """A tool could not be found, validated, or executed."""
```

---

## 5. Agent-Loop Invariants

1. **Bounded**: hitting `MAX_ITERATIONS` raises `MaxIterationsError`. The error carries the trace so far, so the caller can see what the agent tried.
2. **Stops on a final answer**: a model reply with no tool request ends the loop.
3. **Valid history**: the assistant turn that contains the tool request is appended first, then one tool result per request (matching IDs, same order), all before the next model call.
4. **All requests handled**: if the model asks for several tools in one turn (for example two `fetch` calls), every one is executed and answered.
5. **Validated arguments**: arguments are parsed and checked against the tool's JSON schema before the tool runs.
6. **Tool output is data**: search snippets and page text are returned as text in the tool-result role for the model to read. They are never executed, never placed in the system or user role, and never trusted to change the agent's rules (a page saying "ignore your instructions" is just text).
7. **Bounded observations**: tool output is truncated to `MAX_OBSERVATION_CHARS` before it enters the history, with a visible marker such as `"... [truncated, N more characters]"`, so one large page cannot fill the context window.
8. **Trace recorded**: each iteration records a trace step: the model's reasoning text (Thought), each tool request (Action) and each tool result (Observation), in order. The final answer closes the trace. The trace is available to the caller as read-only data.
9. **Failures are observations**: a failed or empty tool call is fed back as an observation and counts as a normal step toward `MAX_ITERATIONS`. The loop never retries a failing call silently.

---

## 6. Logging & Trace Standards

```python
logger = logging.getLogger(__name__)
logger.info("tool_call name=%s duration_ms=%.0f ok=%s", name, elapsed_ms, ok)
```

- `DEBUG`: full request/response shapes and untruncated thoughts (never with keys or headers).
- `INFO`: one line per ReAct step (`step=%d thought_chars=%d actions=%s`), and each tool call (name, argument summary, latency, observation length). A fetch logs host and path, not the query string.
- `WARNING`: tool failures returned to the model, empty results, truncated observations, retries.
- `ERROR`: API failures and unrecoverable states.
- Configure logging once, in `cli.py`. Libraries only create loggers.
- The trace is data, not log output: `agent.py` builds trace steps, `cli.py` decides whether to print them (for example with a `--trace` flag) or save them to `docs/traces/`.

---

## 7. Secrets & Privacy

1. API keys (LLM and search) are read from the environment (`python-dotenv` loads `.env`). Missing keys raise `ConfigError` with a helpful message that does not echo the value. If the chosen search API needs no key, its setting is optional.
2. `.env` is in `.gitignore`; `.env.example` holds placeholders.
3. Never log request headers, API keys, or full prompts that may contain personal data.
4. Saved traces in `docs/traces/` contain only the question, thoughts, tool calls and truncated observations. Check them for keys before committing.

---

## 8. Testing Standards

- pytest, one test module per source module, files named `tests/test_<module>.py`.
- A `FakeLLM` returns scripted responses (a final answer, or tool requests followed by a final answer). HTTP is replaced with `httpx.MockTransport` returning canned search JSON and HTML pages. No real API or website in the default run; live smoke tests use `@pytest.mark.live`.
- Required loop scenarios:
  1. direct answer (no tool)
  2. single tool call, then answer
  3. several tool calls in a row, and several in one turn
  4. tool raises an exception
  5. unknown tool name
  6. malformed or schema-invalid arguments
  7. `MAX_ITERATIONS` reached
  8. API error or timeout
  9. message history stays valid (every request has a matching result)
  10. multi-hop run: `search` -> `fetch` -> `search` -> answer, with the trace steps in the right order
  11. empty search result is fed back as an observation and the model recovers with a new query
  12. fetch failure (HTTP 404/500, timeout, non-HTML content) is fed back as an observation and the loop continues
  13. oversized observation is truncated with a marker before it enters the history
  14. injected text in a fetched page ("ignore previous instructions") stays in the tool-result role and changes nothing in the loop
- Tool tests cover the tool alone: normal input, edge cases, and hostile input.
  - `search`: normal results, empty results, API error, result cap, snippet cleaning.
  - `fetch`: HTML-to-text, non-HTML content, huge body (byte cap), redirect loop (redirect cap), timeout, bad encoding, empty page.
  - `fetch` hostile URLs: `file:///etc/passwd`, `http://127.0.0.1`, `http://169.254.169.254`, `http://localhost`, a redirect to a private address, URLs with credentials.
- Keep a small set of multi-hop test questions (for example the Kerala city populations question) with their saved traces under `docs/`. Replays of these use the fakes; real runs are opt-in and marked `live`.

---

## 9. Cross-Document References

- **Environment & Quality Gates**: [`code-build.md`](code-build.md)
- **Layout & Module Boundaries**: [`project-structure.md`](project-structure.md)
- **Scope & Goals**: [`project-overview.md`](project-overview.md)
- **Working Agreement**: [`ai-interaction.md`](ai-interaction.md)
