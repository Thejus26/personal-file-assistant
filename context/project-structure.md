# Project Structure & Repository Layout: Personal File Assistant

- **Document**: `context/project-structure.md`
- **Component**: Architecture, Repository Layout & Module Organization
- **Reference Documents**: [`project-overview.md`](project-overview.md), [`specs/spec-roadmap.md`](specs/spec-roadmap.md), [`coding-standards.md`](coding-standards.md), [`code-build.md`](code-build.md)
- **Target Architecture**: Small Python 3.10+ package with a hand-written tool-calling loop (no framework), reusing the core loop from `01-tool-calling-assistant`, plus a sandbox guard that every file tool must pass through
- **Status**: Implemented layout matching the final code (specs 01–22). Update this file whenever a module is added, moved, or removed.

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
│   └── specs/                # spec-roadmap.md (task list) + specs 01–23
├── docs/                     # write-ups and saved live runs
│   ├── llm-provider.md       # Groq API request/reply formats and model choice
│   ├── sandbox-decision.md   # Option A sandbox enforcement decision
│   ├── scenarios.md          # SC-01 to SC-12 definitions and coverage map
│   └── transcripts/          # README.md (findings) + SC-01 to SC-12 live transcripts
├── scripts/                  # helper scripts for live runs and transcript hygiene
│   ├── live_setup.py         # rebuilds throwaway live sandbox folder
│   ├── run_live.py           # captures merged, chronological output of a live run
│   └── scan_transcripts.py   # stdlib secrets/path scanner (UTF-16 BOM aware)
├── sandbox/                  # the development sandbox folder with sample files (git-ignored)
├── src/
│   └── assistant/
│       ├── __init__.py
│       ├── __main__.py       # `python -m assistant` -> cli.main()
│       ├── cli.py            # entry point; the only module that prints or prompts
│       ├── agent.py          # SYSTEM_PROMPT + Agent tool-calling loop
│       ├── llm.py            # LLMClient protocol, GroqLLMClient, build_llm_client
│       ├── logtext.py        # log-safe text sanitization (file names are untrusted too)
│       ├── config.py         # env loading, Settings, defaults (limits, timeout, retries)
│       ├── errors.py         # AssistantError hierarchy
│       ├── models.py         # shared data types: Message, ToolRequest, ToolResult, ToolSchema, LLMResponse
│       └── tools/
│           ├── __init__.py   # build_default_registry(settings, confirm_rename=None) + ConfirmRename
│           ├── registry.py   # ToolRegistry, ToolFunction, jsonschema validation
│           ├── _sandbox.py   # path guard: resolve_in_sandbox, validate_new_name, link/name checks
│           ├── _text.py      # clean_text: strip control/invisible chars, collapse whitespace, cap length
│           ├── list_files.py # build_list_files_tool: list entries in sandbox or subfolder
│           ├── read_file.py  # build_read_file_tool: read UTF-8 text file -> cleaned, capped text
│           └── rename_file.py# build_rename_file_tool: safe rename within same folder, optional confirm
├── tests/
│   ├── __init__.py
│   ├── conftest.py           # shared tmp_path sandbox fixture with sample files and outside secret
│   ├── fakes.py              # FakeLLM, RunResult, run_scripted, response builders, assert_history_valid
│   ├── helpers.py            # build_echo_registry, make_link (symlink/junction fallback)
│   ├── scenario_data.py      # typed records for SC-01 to SC-12
│   ├── test_agent_core.py
│   ├── test_agent_dispatch.py
│   ├── test_agent_e2e.py
│   ├── test_agent_guards.py
│   ├── test_agent_prompt.py
│   ├── test_agent_truncation.py
│   ├── test_cli.py
│   ├── test_config.py
│   ├── test_default_registry.py
│   ├── test_errors.py
│   ├── test_fakes.py
│   ├── test_list_files.py
│   ├── test_live_llm.py      # @pytest.mark.live smoke test, deselected by default
│   ├── test_live_setup.py
│   ├── test_llm_client.py
│   ├── test_logging.py
│   ├── test_logtext.py
│   ├── test_models.py
│   ├── test_package.py
│   ├── test_read_file.py
│   ├── test_registry.py
│   ├── test_rename_file.py
│   ├── test_run_live.py
│   ├── test_sandbox.py       # hostile paths: .., absolute, symlink out, junction, drive letters, ADS, reserved names
│   ├── test_sandbox_fixture.py
│   ├── test_sandbox_guard.py
│   ├── test_scan_transcripts.py
│   ├── test_scenarios.py     # replays SC-01..SC-12 and checks heading/mapping consistency
│   └── test_text.py
├── README.md                 # setup, usage, safety model, known limits, lessons learned
├── pyproject.toml            # setuptools, ruff, strict mypy, pytest settings
├── requirements.txt          # pinned runtime dependencies
├── requirements-dev.txt      # pinned pytest, ruff, mypy, types-jsonschema
├── .env.example              # placeholder LLM_API_KEY, MODEL_NAME, SANDBOX_DIR, optional limits
├── .env                      # real keys (git-ignored)
└── .gitignore
```

---

## 3. Module Responsibilities

| Module | Responsibility | May import | Must not import |
|---|---|---|---|
| `cli.py` | Parse CLI args, configure logging on `stderr`, prompt for `[y/N]` rename confirmation, wire `Settings`, `ToolRegistry`, `LLMClient`, and `Agent`, run single or interactive mode, map errors to exit codes (`0`, `1`, `2`, `3`, `4`, `130`) | `agent`, `llm` (`LLMClient`, `build_llm_client`), `tools` (`ConfirmRename`, `build_default_registry`), `config`, `errors` | individual tool modules, `tools._sandbox` |
| `agent.py` | Keep immutable message `history`, expose `SYSTEM_PROMPT`, call the LLM, dispatch tool requests sequentially, enforce `max_iterations`, stop on a final answer, catch `ToolError` and truncate observations, log one line per step/call | `llm` (`LLMClient`), `logtext`, `models`, `tools.registry`, `errors` | `cli`, `config`, individual tool modules |
| `llm.py` | `LLMClient` protocol, `GroqLLMClient`, and `build_llm_client`: build OpenAI-compatible requests, enforce timeout and 5 MB response cap, bounded retries with `Retry-After` capping, secret-safe error mapping | `httpx`, `models`, `config`, `errors` | `agent`, `tools` |
| `logtext.py` | `safe_log_text`: sanitize untrusted strings (file names, paths, tool args) for single-line, bounded logging | stdlib | `agent`, `llm`, `tools`, `cli` |
| `models.py` | Shared data types (`Message`, `ToolRequest`, `ToolResult`, `ToolSchema`, `LLMResponse`) | stdlib | everything else in the package |
| `tools/registry.py` | `ToolRegistry` and `ToolFunction`: store schemas/handlers, look up by name, validate arguments with `jsonschema.Draft202012Validator`, convert failures to `ToolError` subclasses | `jsonschema`, `models`, `errors` | `agent`, `llm`, individual tool modules |
| `tools/__init__.py` | `build_default_registry(settings: Settings, confirm_rename: ConfirmRename | None = None) -> ToolRegistry` and re-export `ConfirmRename` | `tools.registry`, `tools.list_files`, `tools.read_file`, `tools.rename_file`, `config` | `agent`, `llm` |
| `tools/_sandbox.py` | Single path guard (`resolve_in_sandbox`, `validate_new_name`, `display_path`, `is_link_stat`, `paths_equal`, `LINK_REPARSE_TAGS`, `MAX_NAME_LENGTH`): reject escapes, absolute/UNC/drive/`\\?\` paths, links leaving root, reserved Windows names, trailing dots/spaces, and `:` | `errors`, stdlib | everything else in the package |
| `tools/list_files.py` | `build_list_files_tool`: list entries (name, type, size) of the sandbox or a subfolder up to `max_entries`; label links `[link]` without following them; empty folder is a normal reply | `models`, `errors`, `tools._sandbox`, `tools._text`, `tools.registry` (`ToolFunction`) | `agent`, `llm`, `config` |
| `tools/read_file.py` | `build_read_file_tool`: read one regular UTF-8 text file through the guard up to `max_read_bytes`, refuse binary files, clean and cap at `max_file_chars` with a truncation marker | `models`, `errors`, `tools._sandbox`, `tools._text`, `tools.registry` (`ToolFunction`) | `agent`, `llm`, `config` |
| `tools/rename_file.py` | `build_rename_file_tool` and `ConfirmRename`: rename one existing regular file (no links via `_lexical_source`), validate new name, refuse case-insensitive clashes before and after confirmation, never overwrite or move out | `models`, `errors`, `logtext`, `tools._sandbox`, `tools.registry` (`ToolFunction`) | `agent`, `llm`, `config` |
| `tools/_text.py` | `clean_text`: drop control and invisible characters, collapse whitespace, cap length with truncation marker | stdlib | everything else in the package |
| `config.py` | Load `.env` via `dotenv_values`, expose immutable `Settings` (`llm_api_key` with `repr=False`) and defaults (`MAX_ITERATIONS=10`, `MAX_READ_BYTES=200000`, `MAX_FILE_CHARS=6000`, `MAX_OBSERVATION_CHARS=8000`, `MAX_LIST_ENTRIES=200`, LLM timeout `30.0` s, retries `2`) | stdlib, `python-dotenv`, `errors` | everything else in the package |
| `errors.py` | Exception hierarchy (`AssistantError`, `ToolError`, `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError`, `SandboxError`, `LLMError`, `APIError`, `RateLimitError`, `LLMTimeoutError`, `MaxIterationsError`, `ConfigError`) | nothing | everything else in the package |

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
