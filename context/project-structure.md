# Project Structure & Repository Layout: Personal File Assistant

- **Document**: `context/project-structure.md`
- **Component**: Architecture, Repository Layout & Module Organization
- **Reference Documents**: [`project-overview.md`](project-overview.md), [`specs/spec-roadmap.md`](specs/spec-roadmap.md), [`coding-standards.md`](coding-standards.md), [`code-build.md`](code-build.md)
- **Target Architecture**: Small Python 3.10+ package with a hand-written tool-calling loop (no framework), reusing the core loop from `01-tool-calling-assistant`, plus a sandbox guard that every file tool must pass through
- **Status**: Proposed layout, nothing built yet. Adjust it when the code needs it, and update this file in the same change.

---

## 1. Overview & Architectural Principles

The project is a plain Python loop that manages files for the user: send a prompt to an LLM API, let the model request a tool (`list_files`, `read_file` or `rename_file`), run the tool inside the sandbox, feed the result back, and repeat until the model answers or the step limit is reached. There is no `summarize` tool: the model summarizes by calling `read_file` and writing the summary itself. The layout keeps each job in its own small module so the loop stays easy to read and, above all, so the sandbox check lives in exactly one place.

The package keeps the name `assistant` (inherited from project 01). The file behaviour comes from the system prompt, the three tools and the sandbox guard, not from a different package layout.

Principles:
1. **One job per module**: the loop, the LLM client, the sandbox guard, the tools and the CLI do not mix.
2. **Dependencies point one way**: `cli -> agent -> llm / tools -> config / errors`. Lower layers never import higher ones.
3. **One gate to the filesystem**: every tool turns a model-supplied path into a real path only through `tools/_sandbox.py`. No tool calls `open`, `Path.read_text` or `Path.rename` on a path that has not passed the guard.
4. **Least privilege**: the tools are `list_files`, `read_file` and `rename_file`. No delete, write or execute tool exists, so the model cannot ask for one.
5. **The LLM is replaceable**: the loop talks to a small `LLMClient` interface, so tests can pass in a scripted fake.
6. **File contents are untrusted**: text read from a file is cleaned and capped inside the tool, stays in the tool-result role, and never changes the agent's rules.

```
+-----------------------------------------------------------+
|  cli.py     user request / printed answer / rename prompt |
+----------------+------------------------------------------+
                 |
+----------------v-------------+
|  agent.py  tool-calling loop:|
|  history, MAX_ITERATIONS,    |
|  stop, truncation, logging   |
+--------------+---------------+-------------+
               |                             |
+--------------v-----------+   +-------------v------------------+
|  llm.py                  |   |  tools/                        |
|  LLMClient (API wrapper) |   |  registry, list_files,         |
+--------------+-----------+   |  read_file, rename_file        |
               |               +-------------+------------------+
               |                             |
               |               +-------------v------------------+
               |               |  tools/_sandbox.py  path guard |
               |               |  (the only way to a real path) |
               |               +-------------+------------------+
               |                             |
+--------------v-----------------------------v--------------+
|  config.py (env, sandbox root, limits)  errors.py          |
+-----------------------------------------------------------+
```

---

## 2. Repository Layout

```
03-personal-file-assistant/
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
├── docs/                     # write-ups (created when needed)
│   ├── scenarios.md          # test scenarios, including sandbox-escape attempts
│   └── transcripts/          # saved agent runs, one file per scenario
├── sandbox/                  # the development sandbox folder with sample files (git-ignored)
├── src/
│   └── assistant/
│       ├── __init__.py
│       ├── __main__.py       # `python -m assistant` -> cli.main()
│       ├── cli.py            # entry point; the only module that prints or prompts
│       ├── agent.py          # the tool-calling loop
│       ├── llm.py            # LLMClient interface + the real provider client
│       ├── logtext.py        # log-safe text sanitization (file names are untrusted too)
│       ├── config.py         # env loading, SANDBOX_DIR, MODEL_NAME, MAX_ITERATIONS, size caps, timeouts
│       ├── errors.py         # AssistantError hierarchy
│       ├── models.py         # shared data types: Message, ToolRequest, ToolResult, ToolSchema, LLMResponse
│       └── tools/
│           ├── __init__.py   # build_default_registry(settings, confirm_rename=None)
│           ├── registry.py   # name -> function map, JSON schemas, argument validation
│           ├── _sandbox.py   # path guard: resolve, confine to the root, refuse escapes
│           ├── _text.py      # shared cleaning of file text (control characters, length cap)
│           ├── list_files.py # list entries in the sandbox (or a subfolder of it)
│           ├── read_file.py  # read one text file -> cleaned, capped text
│           └── rename_file.py# rename one file inside the sandbox, never overwrite
├── tests/
│   ├── __init__.py
│   ├── conftest.py           # shared fixtures, including a tmp_path sandbox with sample files
│   ├── fakes.py              # FakeLLM, response builders, assert_history_valid
│   ├── test_agent_*.py       # core, dispatch, guards, truncation (one file per loop concern)
│   ├── test_cli.py
│   ├── test_config.py
│   ├── test_errors.py
│   ├── test_llm_client.py
│   ├── test_models.py
│   ├── test_registry.py
│   ├── test_sandbox.py       # hostile paths: .., absolute, symlink out, junction, drive letters, ADS, reserved names
│   ├── test_text.py
│   ├── test_list_files.py
│   ├── test_read_file.py
│   ├── test_rename_file.py   # clash, missing source, move-out attempt, invalid new name
│   ├── test_scenarios.py     # replays docs/scenarios.md with scripted fakes
│   └── test_live_llm.py      # @pytest.mark.live smoke test, deselected by default
├── README.md                 # goal and "what failed / what I learned" notes
├── pyproject.toml            # ruff, mypy, pytest settings
├── requirements.txt          # pinned runtime dependencies
├── requirements-dev.txt      # pinned pytest, ruff, mypy
├── .env.example              # placeholder API key, model name and SANDBOX_DIR (committed)
├── .env                      # real keys (git-ignored)
└── .gitignore
```

Only create a file when a feature needs it. This tree is the target, not a checklist. A `trace.py` (render or save the step-by-step run) is not planned; add it only if the scenario write-ups need it.

---

## 3. Module Responsibilities

| Module | Responsibility | May import | Must not import |
|---|---|---|---|
| `cli.py` | Read the user's request, call the agent, print the answer, configure logging, wire everything together, ask for rename confirmation if that option is chosen, map errors to exit codes | `agent`, `llm` (`build_llm_client`), `tools` (`build_default_registry` only), `config`, `errors` | individual tool modules, `tools._sandbox` |
| `agent.py` | Keep the message history, call the LLM, dispatch tool requests, enforce `max_iterations`, stop on a final answer, truncate observations, log one line per step | `llm` (the `LLMClient` protocol), `models`, `tools.registry`, `config`, `errors` | `cli`, individual tool modules |
| `llm.py` | The `LLMClient` protocol, the real provider client and the retry wrapper: build the request, send it, parse the reply, apply timeouts | `models`, `config`, `errors` | `agent`, `tools` |
| `logtext.py` | Sanitize untrusted strings (file names, paths, file text) for single-line, bounded logging | stdlib | `agent`, `llm`, `tools`, `cli` |
| `models.py` | Shared data types (`Message`, `ToolRequest`, `ToolResult`, `ToolSchema`, `LLMResponse`) | stdlib | everything else in the package |
| `tools/registry.py` | Hold tool schemas and functions, look up by name, validate arguments, run the tool, convert failures to `ToolError` | `models`, `errors` | `agent`, `llm`, individual tool modules |
| `tools/__init__.py` | `build_default_registry`: create the registry, bind the sandbox root, register the three tools | `tools.registry`, tool modules, `tools._sandbox`, `config`, `models` | `agent`, `llm` |
| `tools/_sandbox.py` | The path guard: take the sandbox root and a model-supplied relative path, resolve it (following symlinks), confirm it is still inside the root, and return a safe `Path` or raise `ToolError`; reject absolute paths, `..` that escapes, symlinks and junctions that leave the folder | `errors`, stdlib | everything else in the package |
| `tools/list_files.py` | One tool: list names, types and sizes of entries in the sandbox or a subfolder; an empty folder is a normal reply | `models`, `errors`, `config`, `tools._sandbox`, `tools._text` | `agent`, `llm`, `registry` (the `ToolFunction` type alias is the one exception) |
| `tools/read_file.py` | One tool: read a text file through the guard, refuse binary or unreadable files with a clear message, clean and cap the length | `models`, `errors`, `config`, `tools._sandbox`, `tools._text` | `agent`, `llm`, `registry` (same exception) |
| `tools/rename_file.py` | One tool: rename a file through the guard; the new name must be a plain file name (no separators), must not already exist, and must stay in the same folder | `models`, `errors`, `tools._sandbox` | `agent`, `llm`, `registry` (same exception) |
| `tools/_text.py` | Clean file text before it reaches the model: drop control and invisible characters, collapse whitespace, cap length | stdlib | everything else in the package |
| `config.py` | Load `.env`, expose `Settings` and constants (`SANDBOX_DIR`, `MAX_ITERATIONS`, `MAX_FILE_CHARS`, `MAX_OBSERVATION_CHARS`, `MAX_LIST_ENTRIES`, timeouts) | stdlib, `python-dotenv`, `errors` | everything else in the package |
| `errors.py` | Exception hierarchy (`AssistantError`, `ToolError`, `SandboxError`, `LLMError`, `MaxIterationsError`, `ConfigError`) | nothing | everything else in the package |

---

## 4. Data Flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User (cli.py)
    participant A as Agent loop (agent.py)
    participant L as LLMClient (llm.py)
    participant R as Registry (tools/)
    participant G as Sandbox guard (_sandbox.py)
    participant T as Tool (list / read / rename)

    U->>A: run("Summarize notes.txt, then rename it to notes-summary.txt")
    A->>A: append user message to history
    loop until final answer or MAX_ITERATIONS
        A->>L: send(history, tool schemas)
        L-->>A: reply (text and/or tool requests)
        alt reply has tool requests
            A->>A: append assistant turn
            A->>R: execute(name, arguments)
            R->>R: validate arguments against schema
            R->>T: call tool
            T->>G: resolve(path) inside sandbox root
            G-->>T: safe Path, or SandboxError for an escape
            T-->>R: cleaned, capped text or exception
            R-->>A: observation text (errors and empty results become text)
            A->>A: truncate, append tool result (matching id)
        else reply is a final answer
            A-->>U: answer text
        end
    end
    Note over A,U: MAX_ITERATIONS reached -> MaxIterationsError
```

A refused path (for example `../secret.txt`) is not a crash. The guard raises, the registry turns it into an error observation, and the model sees "path is outside the sandbox" and can change course.

---

## 5. File Naming & Placement Rules

- Modules, packages and test files: `snake_case.py`. Classes: `PascalCase`. Functions and variables: `snake_case`. Constants: `UPPER_SNAKE_CASE`.
- Tests mirror source: `src/assistant/tools/read_file.py` is tested by `tests/test_read_file.py`.
- Each tool lives in its own file under `tools/` and exposes its JSON schema next to its function.
- Constants such as the model name, `MAX_ITERATIONS`, size caps and timeouts live in `config.py`, never inline. The sandbox root comes from `SANDBOX_DIR` in `.env`, never hard-coded.
- Tests build their sandbox with pytest's `tmp_path`. They never touch the real `sandbox/` folder or any of the user's own files.
- New feature specs go in `context/specs/<feature-name>.md`. Research output goes in `docs/` or `context/specs/`.
- The test scenarios live in `docs/scenarios.md`; saved runs go in `docs/transcripts/<scenario-slug>.md`.
- Never commit `.env`, `.venv/`, `sandbox/` contents, caches, or `graphify-out/`.

---

## 6. Updating This Document

When a feature adds, moves or removes a module, update sections 2 and 3 in the same commit, and mark it in `context/current-feature.md`.

Settled decisions:
- **How to enforce the sandbox**: path checks only (option A), see [`docs/sandbox-decision.md`](../docs/sandbox-decision.md). Affects `tools/_sandbox.py` and `tests/test_sandbox.py`; no new module is added.

Open decisions from `project-overview.md` that will change this file once settled:
- **Whether `rename` needs user confirmation**: **Decided: yes** — `rename_file` accepts a `ConfirmRename` callback, wired in `tools/__init__.py` and prompted in `cli.py`.
- **Which file types to support and how to treat large or binary files**: affects `tools/read_file.py` and `tools/_text.py`.
- **How to cap the content passed to the model**: the limits in `config.py` (`MAX_FILE_CHARS`, `MAX_OBSERVATION_CHARS`).
