# Project Structure & Repository Layout: ReAct Research Agent

- **Document**: `context/project-structure.md`
- **Component**: Architecture, Repository Layout & Module Organization
- **Reference Documents**: [`project-overview.md`](project-overview.md), [`specs/spec-roadmap.md`](specs/spec-roadmap.md), [`coding-standards.md`](coding-standards.md), [`code-build.md`](code-build.md)
- **Target Architecture**: Small Python 3.10+ package with a hand-written ReAct loop (no framework), reusing the core tool-calling loop from `01-tool-calling-assistant`
- **Status**: Default layout. Adjust it when the code needs it, and update this file in the same change.

---

## 1. Overview & Architectural Principles

The project is a plain Python loop that researches a question: send a prompt to an LLM API, let the model reason and request a tool (`search` or `fetch`), run the tool, feed the observation back, and repeat until the model answers or the step limit is reached. Each pass is one ReAct step: **Thought** (the model's reasoning text), **Action** (a tool request), **Observation** (the tool result). The layout keeps each job in its own small module so the loop stays easy to read and every piece can be tested alone.

The package keeps the name `assistant` (inherited from project 01 and used by the specs). The research behaviour comes from the system prompt, the two tools and the trace, not from a different package layout.

Principles:
1. **One job per module**: the loop, the LLM client, the tools, the trace output and the CLI do not mix.
2. **Dependencies point one way**: `cli -> agent -> llm / tools -> config / errors`. Lower layers never import higher ones.
3. **The LLM is replaceable**: the loop talks to a small `LLMClient` interface, so tests can pass in a scripted fake.
4. **Tools are plug-ins**: adding a tool means adding one module and registering its schema. The loop does not change.
5. **The web is untrusted**: search results and page text are cleaned and capped inside the tools, before the loop ever sees them.

```
+-----------------------------------------------------------+
|  cli.py        user question / printed answer and trace   |
+----------------+-----------------------------+------------+
                 |                             |
+----------------v-------------+   +-----------v------------+
|  agent.py  ReAct loop:       |   |  trace.py              |
|  history, MAX_ITERATIONS,    |   |  render / save a trace |
|  stop, trace, truncation     |   +------------------------+
+--------------+---------------+-------------+
               |                             |
+--------------v-----------+   +-------------v--------------+
|  llm.py                  |   |  tools/                    |
|  LLMClient (API wrapper) |   |  registry, search, fetch   |
+--------------+-----------+   +-------------+--------------+
               |                             |
+--------------v-----------------------------v--------------+
|  config.py (env, limits)      errors.py (AssistantError)  |
+-----------------------------------------------------------+
```

---

## 2. Repository Layout

```
02-react-research-agent/
├── .claude/                  # Claude Code config: settings, hooks, rules, skills, agents
├── .agents/                  # Same configuration for the other agent runtime
├── context/                  # Project documentation (this folder)
│   ├── project-overview.md
│   ├── project-structure.md
│   ├── coding-standards.md
│   ├── code-build.md
│   ├── ai-interaction.md
│   ├── current-feature.md    # the feature being built (managed by /feature)
│   ├── feature-history.md    # archive of completed features
│   ├── specs/                # spec-roadmap.md (task list) + one spec per task, loaded with /feature load <name>
│   ├── research/             # research prompts for /research (created when needed)
│   └── errors/               # error reports and ledger for /error (created when needed)
├── docs/                     # research output and write-ups (created when needed)
│   ├── questions.md          # the multi-hop test questions
│   └── traces/               # saved reasoning traces, one file per question
├── src/
│   └── assistant/
│       ├── __init__.py
│       ├── __main__.py       # `python -m assistant` -> cli.main()
│       ├── cli.py            # entry point; the only module that prints
│       ├── agent.py          # the ReAct loop
│       ├── llm.py            # LLMClient interface + the real provider client
│       ├── logtext.py        # log-safe text sanitization (single-line, bounded)
│       ├── config.py         # env loading, MAX_ITERATIONS, MODEL_NAME, timeouts, size caps
│       ├── errors.py         # AssistantError hierarchy
│       ├── models.py         # shared data types: Message, ToolRequest, ToolResult, ToolSchema, LLMResponse, TraceStep
│       ├── trace.py          # render a list of TraceStep as text / JSON, save to a file
│       └── tools/
│           ├── __init__.py
│           ├── registry.py   # name -> function map, JSON schemas, argument validation
│           ├── _text.py      # shared cleaning of outside text (control/invisible characters, whitespace, length cap)
│           ├── _html.py      # HTML -> readable text (drop scripts, styles, nav; keep title and body text)
│           ├── _urlguard.py  # URL checks for fetch: scheme, host, private/loopback/metadata addresses
│           ├── search.py     # web search API lookup -> titles, URLs, snippets
│           └── fetch.py      # page retrieval -> cleaned, capped text
├── tests/
│   ├── __init__.py
│   ├── conftest.py           # shared fixtures
│   ├── fakes.py              # FakeLLM, response builders, httpx.MockTransport helpers, assert_history_valid
│   ├── test_agent_*.py       # core, dispatch, guards, prompt, research, trace, truncation (one file per loop concern)
│   ├── test_cli.py
│   ├── test_config.py
│   ├── test_default_registry.py
│   ├── test_errors.py
│   ├── test_fakes.py         # tests of the fakes themselves
│   ├── test_live_llm.py      # @pytest.mark.live smoke test, deselected by default
│   ├── test_llm_client.py
│   ├── test_logging.py
│   ├── test_models.py
│   ├── test_package.py
│   ├── test_registry.py
│   ├── test_text.py
│   ├── test_html.py
│   ├── test_urlguard.py
│   ├── test_search.py
│   ├── test_fetch.py
│   ├── test_trace.py         # roughly one test module per source module
│   └── test_questions.py     # replays the multi-hop questions with scripted fakes
├── README.md                 # goal and "what failed / what I learned" notes
├── pyproject.toml            # ruff, mypy, pytest settings
├── requirements.txt          # pinned runtime dependencies
├── requirements-dev.txt      # pinned pytest, ruff, mypy
├── .env.example              # placeholder API keys and model name (committed)
├── .env                      # real keys (git-ignored)
└── .gitignore
```

Only create a file when a feature needs it. This tree is the target, not a checklist.

---

## 3. Module Responsibilities

| Module | Responsibility | May import | Must not import |
|---|---|---|---|
| `cli.py` | Read the user's question, call the agent, print the answer (and the trace on request), configure logging, wire everything together, map errors to exit codes | `agent`, `llm` (`build_llm_client`), `tools` (`build_default_registry` only), `trace`, `config`, `errors` | individual tool modules |
| `agent.py` | Keep the message history, call the LLM, dispatch tool requests, record a `TraceStep` per iteration, enforce `max_iterations`, stop on a final answer, truncate observations | `llm` (the `LLMClient` protocol), `models`, `tools.registry`, `config`, `errors` | `cli`, `trace`, individual tool modules |
| `llm.py` | The `LLMClient` protocol, the real provider client and the retry wrapper: build the request, send it, parse the reply, apply timeouts | `models`, `config`, `errors` | `agent`, `tools` |
| `logtext.py` | Sanitize untrusted strings for single-line, bounded logging | stdlib | `agent`, `llm`, `tools`, `cli` |
| `models.py` | Shared data types (`Message`, `ToolRequest`, `ToolResult`, `ToolSchema`, `LLMResponse`, `TraceStep`) | stdlib | everything else in the package |
| `trace.py` | Turn a sequence of `TraceStep` into readable text or JSON (Thought / Action / Observation), and save it to a file | `models`, stdlib | `agent`, `llm`, `tools`, `cli` |
| `tools/registry.py` | Hold tool schemas and functions, look up by name, validate arguments, run the tool, convert failures to `ToolError` | `models`, `errors` | `agent`, `llm`, individual tool modules |
| `tools/__init__.py` | `build_default_registry`: create the registry, build the shared `httpx.Client`, register `search` and `fetch` | `tools.registry`, tool modules, `config`, `models` | `agent`, `llm` |
| `tools/search.py` | One tool: call the search API, return a short numbered list of title, URL and snippet; "no results" is a normal reply | `models`, `errors`, `config`, `tools._text` | `agent`, `llm`, `registry` (the `ToolFunction` type alias is the one exception) |
| `tools/fetch.py` | One tool: validate the URL, download with timeout, byte cap and redirect cap, convert to text, clean and cap the length | `models`, `errors`, `config`, `tools._text`, `tools._html`, `tools._urlguard` | `agent`, `llm`, `registry` (same exception) |
| `tools/_urlguard.py` | Decide if a URL may be fetched: scheme `http`/`https` only, no credentials, no loopback / private / link-local / metadata hosts; reused for every redirect | `errors`, stdlib | everything else in the package |
| `tools/_html.py` | Convert HTML to readable text: drop `script`, `style`, `nav` and similar, keep title and visible text | stdlib (or the chosen HTML library) | everything else in the package |
| `tools/_text.py` | Clean text from outside services before it reaches the model: drop control and invisible characters, collapse whitespace, cap length | stdlib | everything else in the package |
| `config.py` | Load `.env`, expose `Settings` and constants (`MAX_ITERATIONS`, `MAX_OBSERVATION_CHARS`, `MAX_FETCH_BYTES`, `MAX_REDIRECTS`, `MAX_SEARCH_RESULTS`, timeouts) | stdlib, `python-dotenv`, `errors` | everything else in the package |
| `errors.py` | Exception hierarchy | nothing | everything else in the package |

---

## 4. Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User (cli.py)
    participant A as Agent loop (agent.py)
    participant L as LLMClient (llm.py)
    participant R as Registry (tools/)
    participant T as Tool (search / fetch)

    U->>A: run("Compare the populations of the three largest cities in Kerala")
    A->>A: append user message to history
    loop until final answer or MAX_ITERATIONS
        A->>L: send(history, tool schemas)
        L-->>A: reply (reasoning text and/or tool requests)
        alt reply has tool requests
            A->>A: append assistant turn, record Thought + Action
            A->>R: execute(name, arguments)
            R->>R: validate arguments against schema
            R->>T: call tool
            T-->>R: cleaned, capped text or exception
            R-->>A: observation text (errors and empty results become text)
            A->>A: truncate, append tool result (matching id), record Observation
        else reply is a final answer
            A->>A: record final step
            A-->>U: answer text (trace available alongside)
        end
    end
    Note over A,U: MAX_ITERATIONS reached -> MaxIterationsError (with the trace so far)
```

---

## 5. File Naming & Placement Rules

- Modules, packages and test files: `snake_case.py`. Classes: `PascalCase`. Functions and variables: `snake_case`. Constants: `UPPER_SNAKE_CASE`.
- Tests mirror source: `src/assistant/tools/fetch.py` is tested by `tests/test_fetch.py`.
- Each tool lives in its own file under `tools/` and exposes its JSON schema next to its function.
- Constants such as the model name, `MAX_ITERATIONS`, size caps and timeouts live in `config.py`, never inline.
- New feature specs go in `context/specs/<feature-name>.md`. Research output goes in `docs/` or `context/specs/`.
- The multi-hop test questions live in `docs/questions.md`; their traces go in `docs/traces/<question-slug>.md` (or `.json`).
- Never commit `.env`, `.venv/`, caches, or `graphify-out/`.

---

## 6. Updating This Document

When a feature adds, moves or removes a module, update sections 2 and 3 in the same commit, and mark it in `context/current-feature.md`.

Open decisions from `project-overview.md` that will change this file once settled: which search API (affects `tools/search.py` and `.env.example`) and how to limit page content (the caps in `config.py`; adjust `tools/_html.py` if extraction needs to be smarter).
