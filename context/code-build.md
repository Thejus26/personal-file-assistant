# Python Environment & Verification Plan (`.venv`)

- **Document**: `context/code-build.md`
- **Component**: Environment, Dependencies, Testing Harness & Quality Gates
- **Target Stack**: Python 3.10+, `.venv` virtual environment, pytest, ruff, mypy
- **Status**: Authoritative Build Specification
- **Enforced by**: `.claude/rules/build.md` and the `guard-python-env.py` hook (mirrored in `.agents/`)

---

## 1. Overview & Philosophy

This project has no compile step. "Building" means creating a clean, reproducible Python environment and running the quality gates against it.

1. **Project-local environment**: every Python command runs through `.venv`. Nothing is installed globally, so this project cannot break (or be broken by) other Python projects on the machine.
2. **Pinned dependencies**: `requirements.txt` (runtime) and `requirements-dev.txt` (test and lint tools) pin exact versions, so a fresh clone behaves the same.
3. **Offline, deterministic tests**: the suite uses a fake LLM client and a mocked HTTP transport (`httpx.MockTransport`). It costs nothing, needs no API key, never touches the network, and gives the same result every run. This matters more here than in project 01, because search and fetch would otherwise make tests depend on live websites.
4. **Secrets stay out of the repo**: keys live in `.env`; only `.env.example` is committed.
5. **Live runs are opt-in**: the real LLM and the real search API and websites are only used by `python -m assistant` and by tests marked `live`.

```mermaid
flowchart TD
    Sys["System Python 3.10+<br/>(used once)"] -->|python -m venv .venv| Venv[".venv/"]
    Req["requirements.txt<br/>requirements-dev.txt"] -->|pip install -r| Venv
    Venv --> Tests["pytest -q<br/>(fake LLM + mock HTTP, offline)"]
    Venv --> Lint["ruff check . / ruff format --check ."]
    Venv --> Types["mypy src"]
    Venv --> Run["python -m assistant<br/>(real LLM + search + web, needs .env)"]
    Env[".env<br/>(API keys, git-ignored)"] --> Run
```

---

## 2. One-Time Setup (PowerShell, from the project root)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .     # makes `python -m assistant` work from src/
Copy-Item .env.example .env   # then put your real API keys in .env
```

Suggested starting contents:

| File | Contents |
|---|---|
| `requirements.txt` | `python-dotenv`, `httpx` (LLM-independent HTTP for `search` and `fetch`), `jsonschema` (or `pydantic`), plus the chosen provider SDK if you use one. Add an HTML parsing library (for example `beautifulsoup4`) only if the standard library `html.parser` is not enough for `tools/_html.py`. Pin versions. |
| `requirements-dev.txt` | `pytest`, `ruff`, `mypy`, `types-jsonschema` (and `graphify` if you use the knowledge graph). Pin versions. |
| `.env.example` | `LLM_API_KEY=your-key-here`, `MODEL_NAME=your-model-name`, and `SEARCH_API_KEY=your-search-key-here` (omit if the chosen search API needs no key), plus optional overrides for limits such as `MAX_ITERATIONS`. Names are provider-neutral; see `specs/config-loading.md`. |
| `.gitignore` | `.venv/`, `.env`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/` |

The search API is Tavily (decided in S2-T4, see `docs/search-api.md`), so `SEARCH_API_KEY` is a Tavily key and is required for live search. Offline tests do not need it.

---

## 3. Daily Commands

| Action | Command |
|---|---|
| **Run tests** | `.\.venv\Scripts\python.exe -m pytest -q` |
| **Run one test** | `.\.venv\Scripts\python.exe -m pytest -q tests\test_agent_guards.py -k max_iterations` |
| **Lint** | `.\.venv\Scripts\python.exe -m ruff check .` |
| **Auto-fix lint** | `.\.venv\Scripts\python.exe -m ruff check . --fix` |
| **Format** | `.\.venv\Scripts\python.exe -m ruff format .` |
| **Format check** | `.\.venv\Scripts\python.exe -m ruff format --check .` |
| **Type check** | `.\.venv\Scripts\python.exe -m mypy src` |
| **Run the research agent** | `.\.venv\Scripts\python.exe -m assistant` |
| **Run with the reasoning trace** | `.\.venv\Scripts\python.exe -m assistant --trace` (also `--save-trace <path>` to write the trace to a file, and `-v` / `-vv` for logging) |
| **Live smoke test** (real LLM, search and web; opt-in) | `.\.venv\Scripts\python.exe -m pytest -q -m live` |
| **Add a dependency** | install it with `.\.venv\Scripts\python.exe -m pip install <pkg>`, then pin it in the right requirements file |

Never call the global `python`, `pip`, `pytest`, `ruff`, or `mypy`. The hook denies it.

---

## 4. Quality Gates

A feature is ready to commit only when all four pass:

1. **Tests**: `pytest -q` is green. New logic has tests for the happy path and the failure paths listed in [`coding-standards.md`](coding-standards.md) section 8, including empty search results, fetch failures, oversized pages and blocked URLs where the feature touches them.
2. **Lint**: `ruff check .` reports nothing.
3. **Format**: `ruff format --check .` reports nothing.
4. **Types**: `mypy src` reports nothing.

Two further checks are done by hand, before a feature that touches the loop or the tools is called done:

- **Trace review**: run at least one multi-hop question from `docs/questions.md` (live, opt-in) and read the trace. Check that each step has a Thought, an Action and an Observation, and that the run ends by answer or by the step limit. Save good and bad traces under `docs/traces/`.
- **Notes**: add what failed and what you learned to `README.md` (this is a project deliverable).

The real `pyproject.toml` (this is what is in the repo; `pip install -e .` uses the `[build-system]` and `[project]` tables):

```toml
[build-system]
requires = ["setuptools>=64"]
build-backend = "setuptools.build_meta"

[project]
name = "react-research-agent"
version = "0.1.0"
requires-python = ">=3.10"

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 100
target-version = "py310"

[tool.ruff.format]
# ruff 0.17 also formats Python code blocks inside Markdown; keep the spec docs as written.
exclude = ["*.md"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "S", "T20"]   # T20 flags print(); S flags eval/exec/shell=True

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]       # assert, and fake keys in tests
"src/assistant/cli.py" = ["T201"]           # only cli.py may print

[tool.mypy]
python_version = "3.10"
strict = true

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
addopts = "-m 'not live' --strict-markers"
markers = [
    "live: marks tests that call a real LLM or network (deselected by default)",
]
```

Add `"tests/**" = [..., "S104"]` or similar ignores only when a test genuinely needs them (for example a hostile-URL test string such as `http://0.0.0.0`), and keep the ignore as narrow as possible.

---

## 5. Continuous Integration (optional, later)

CI is not needed for a solo learning project. If you add it, use GitHub Actions with a manual `workflow_dispatch` trigger first, then run the same four gates:

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.10" }
- run: pip install -r requirements.txt -r requirements-dev.txt
- run: pytest -q && ruff check . && ruff format --check . && mypy src
```

Never put real API keys in CI for the default test run; the suite is offline, and `live` tests stay skipped.

---

## 6. Docker

Not used in this project. Project 06 (coding agent) introduces Docker for sandboxing generated code. Note that `fetch` runs in the normal process, so its safety comes from the URL guard, size caps and timeouts described in `coding-standards.md`, not from a sandbox.
