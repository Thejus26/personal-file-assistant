# Python Environment & Verification Plan (`.venv`)

- **Document**: `context/code-build.md`
- **Component**: Environment, Dependencies, Testing Harness & Quality Gates
- **Target Stack**: Python 3.10+, `.venv` virtual environment, pytest, ruff, mypy
- **Status**: Authoritative Build Specification, matching the implemented repository (specs 01–22).
- **Enforced by**: `.claude/rules/build.md` and the `guard-python-env.py` hook (mirrored in `.agents/`)

---

## 1. Overview & Philosophy

This project has no compile step. "Building" means creating a clean, reproducible Python environment and running the quality gates against it.

1. **Project-local environment**: every Python command runs through `.venv`. Nothing is installed globally, so this project cannot break (or be broken by) other Python projects on the machine.
2. **Pinned dependencies**: `requirements.txt` (runtime) and `requirements-dev.txt` (test and lint tools) pin exact versions, so a fresh clone behaves the same.
3. **Offline, deterministic tests**: the suite uses a fake LLM client and a temporary folder (pytest `tmp_path`) as the sandbox. It costs nothing, needs no API key, never touches the network, never touches real user files, and gives the same result every run.
4. **Safe by construction**: the agent can rename files, so the build process never points it at real data. Tests use `tmp_path`. Manual runs use the git-ignored `sandbox/` folder with throwaway sample files.
5. **Secrets stay out of the repo**: keys live in `.env`; only `.env.example` is committed.
6. **Live runs are opt-in**: the real LLM is only used by `python -m assistant` and by tests marked `live`.

```mermaid
flowchart TD
    Sys["System Python 3.10+<br/>(used once)"] -->|python -m venv .venv| Venv[".venv/"]
    Req["requirements.txt<br/>requirements-dev.txt"] -->|pip install -r| Venv
    Venv --> Tests["pytest -q<br/>(fake LLM + tmp_path sandbox, offline)"]
    Venv --> Lint["ruff check . / ruff format --check ."]
    Venv --> Types["mypy src"]
    Venv --> Run["python -m assistant<br/>(real LLM, needs .env, works on SANDBOX_DIR)"]
    Env[".env<br/>(API key, SANDBOX_DIR, git-ignored)"] --> Run
    Box["sandbox/<br/>(throwaway sample files, git-ignored)"] --> Run
```

---

## 2. One-Time Setup (PowerShell, from the project root)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .     # makes `python -m assistant` work from src/
Copy-Item .env.example .env   # then put your real API key in .env
New-Item -ItemType Directory -Force sandbox        # throwaway folder with sample files for manual runs
```

Current pinned contents:

| File | Contents |
|---|---|
| `requirements.txt` | `python-dotenv==1.2.4`, `jsonschema==4.26.0`, `httpx==0.29.0` |
| `requirements-dev.txt` | `pytest==9.2.0`, `ruff==0.17.7`, `mypy==2.5.0`, `types-jsonschema==4.26.0.20261006` |
| `.env.example` | Required: `LLM_API_KEY=your-key-here`, `MODEL_NAME=openai/gpt-oss-120b`, `SANDBOX_DIR=sandbox` (relative paths resolve against the project root; use a dedicated folder only). Optional commented defaults: `MAX_ITERATIONS=10`, `MAX_READ_BYTES=200000`, `MAX_FILE_CHARS=6000`, `MAX_OBSERVATION_CHARS=8000`, `MAX_LIST_ENTRIES=200`. |
| `.gitignore` | `.venv/`, `.env`, `.env.*` (`!.env.example`), `sandbox/`, `build/`, `dist/`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`, `*.egg-info/`, `.agents/`, `.claude/` |

Offline tests need no key and no `SANDBOX_DIR`: they build their own sandbox in `tmp_path`.

---

## 3. Daily Commands

| Action | Command |
|---|---|
| **Run tests** | `.\.venv\Scripts\python.exe -m pytest -q` |
| **Run one test** | `.\.venv\Scripts\python.exe -m pytest -q tests\test_sandbox.py -k symlink` |
| **Lint** | `.\.venv\Scripts\python.exe -m ruff check .` |
| **Auto-fix lint** | `.\.venv\Scripts\python.exe -m ruff check . --fix` |
| **Format** | `.\.venv\Scripts\python.exe -m ruff format .` |
| **Format check** | `.\.venv\Scripts\python.exe -m ruff format --check .` |
| **Type check** | `.\.venv\Scripts\python.exe -m mypy src` |
| **Run the file assistant (interactive)** | `.\.venv\Scripts\python.exe -m assistant` (works inside `SANDBOX_DIR` only) |
| **Run one request** | `.\.venv\Scripts\python.exe -m assistant "Summarize meeting-2024-03.txt."` (`-v` INFO, `-vv` DEBUG) |
| **Live smoke test** (real LLM, opt-in) | `.\.venv\Scripts\python.exe -m pytest -q -m live` |
| **Rebuild live throwaway folder** | `.\.venv\Scripts\python.exe scripts\live_setup.py` |
| **Run scripted live scenario** | `.\.venv\Scripts\python.exe scripts\run_live.py SC-03 "<request>" --out out.txt` |
| **Scan transcripts for secrets** | `.\.venv\Scripts\python.exe scripts\scan_transcripts.py docs\transcripts` |
| **Add a dependency** | install it with `.\.venv\Scripts\python.exe -m pip install <pkg>`, then pin it in the right requirements file |

Never call the global `python`, `pip`, `pytest`, `ruff`, or `mypy`. The hook denies it.

CLI exit codes: `0` ok, `1` LLM error, `2` usage error, `3` config error, `4` max steps reached, `130` interrupted (`Ctrl+C`).

---

## 4. Quality Gates

A feature is ready to commit only when all four pass:

1. **Tests**: `pytest -q` is green. New logic has tests for the happy path and the failure paths listed in [`coding-standards.md`](coding-standards.md) section 9. A feature that touches paths or file tools needs hostile-path tests (`..`, absolute paths, symlinks, name clashes).
2. **Lint**: `ruff check .` reports nothing.
3. **Format**: `ruff format --check .` reports nothing.
4. **Types**: `mypy src` reports nothing.

Two further checks are done by hand, before a feature that touches the loop, the tools or the sandbox guard is called done:

- **Scenario review**: run at least one scenario from `docs/scenarios.md` (live, opt-in) against the throwaway `sandbox/` folder, including one escape attempt, and read what happened. Check that refused requests came back as observations, that nothing outside `sandbox/` changed, and that the files inside ended up in the expected state. Save good and bad transcripts under `docs/transcripts/`.
- **Notes**: add what failed and what you learned to `README.md` (this is a project deliverable).

Symlink and junction tests: creating a symlink on Windows needs Developer Mode or an elevated shell. Those tests try to create the link and `pytest.skip` with a clear reason if the OS refuses. A skipped escape test is not a pass, so run them at least once on a machine where they can run, and note the result in `README.md`.

The actual `pyproject.toml` (`pip install -e .` uses the `[build-system]` and `[project]` tables):

```toml
[build-system]
requires = ["setuptools>=64"]
build-backend = "setuptools.build_meta"

[project]
name = "personal-file-assistant"
version = "0.1.0"
requires-python = ">=3.10"

[tool.setuptools.packages.find]
where = ["src"]

[tool.ruff]
line-length = 100
target-version = "py310"
# Hook scripts are stdlib-only guard tooling, not part of the package.
extend-exclude = [".claude", ".agents"]

[tool.ruff.format]
# ruff also formats Python code blocks inside Markdown; keep the spec docs as written.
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

Add further `tests/**` ignores only when a test genuinely needs them, and keep each ignore as narrow as possible.

---

## 5. Continuous Integration (optional, later)

CI is not needed for a solo learning project. If you add it, use GitHub Actions with a manual `workflow_dispatch` trigger first, then run the same four gates:

```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.10" }
- run: pip install -r requirements.txt -r requirements-dev.txt
- run: pytest -q && ruff check . && ruff format --check . && mypy src
```

Never put real API keys in CI for the default test run; the suite is offline, and `live` tests stay skipped. CI runners are usually Linux, so path tests that depend on Windows behavior (drive letters, reserved names) must be written to run on any OS or skip cleanly.

---

## 6. Docker

Not used in this project. Project 06 (coding agent) introduces Docker for sandboxing generated code. Here the sandbox is a path guard in `tools/_sandbox.py` (Option A, decided in [`docs/sandbox-decision.md`](../docs/sandbox-decision.md)), not OS-level isolation, so its safety comes from the guard, the three-tool limit, rename confirmation, and the size caps described in `coding-standards.md`.
