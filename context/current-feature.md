# Current Feature: environment-and-tooling

## Status

In Progress

## Goals

Source spec: `context/specs/01-environment-and-tooling.md` (roadmap Sprint 1 > Task 1.1, subtasks 1.1.1 to 1.1.5). Branch: `feature/environment-and-tooling`. Estimate: 4.5 h.

Outcome: a fresh clone reaches a green, empty baseline (four gates exit 0) using only the project-local `.venv`.

### Deliverables

| # | File / path | Content |
|---|---|---|
| 1 | `.venv/` | Created with `python -m venv .venv` (the only global Python call). Git-ignored. |
| 2 | `requirements.txt` | `python-dotenv==<latest stable>` only. Every line pinned with `==`. |
| 3 | `requirements-dev.txt` | `pytest==`, `ruff==`, `mypy==` (latest stable at implementation time). |
| 4 | `pyproject.toml` | Exactly the tables in `context/code-build.md` section 4 (see Notes). |
| 5 | `src/assistant/__init__.py` | Module docstring only. No other application code. |
| 6 | `tests/__init__.py` | Empty. |
| 7 | `tests/test_package.py` | Imports `assistant`, asserts `assistant.__doc__` is truthy. |
| 8 | `.env.example` | Exactly `LLM_API_KEY=your-key-here`, `MODEL_NAME=your-model-name`, `SANDBOX_DIR=sandbox`. |
| 9 | `.gitignore` | `.venv/`, `.env`, `sandbox/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`. |
| 10 | `sandbox/` (local only, git-ignored) | `notes.txt` (a few lines), `meeting-2024-03.txt` (~20 lines), `empty.txt` (0 bytes), `logo.bin` (bytes including `0x00`), `archive/old-notes.txt`. |
| 11 | `README.md` | Setup commands that worked, minimum Python 3.10, and a PowerShell snippet that recreates the `sandbox/` samples. |

### Key Signatures

No graph exists yet (`graphify-out/graph.json` absent), and there is no application code. The only code is:

```python
# src/assistant/__init__.py
"""Personal file assistant: a sandboxed agent that lists, reads, summarizes and renames files."""

# tests/test_package.py
import assistant

def test_package_has_docstring() -> None:
    assert assistant.__doc__
```

### Errors

None. No `AssistantError` subclasses are introduced here (the hierarchy arrives with later specs).

### Tool Schema

Not applicable (no tool in this feature).

### Test Scenarios

- `tests/test_package.py::test_package_has_docstring`: the only test. `pytest -q` reports `1 passed`, exit 0. This also prevents pytest exit code 5 (no tests collected).
- Gate checks (run in this order, each must exit 0):
  1. `.\.venv\Scripts\python.exe -m pytest -q`
  2. `.\.venv\Scripts\python.exe -m ruff check .`
  3. `.\.venv\Scripts\python.exe -m ruff format --check .`
  4. `.\.venv\Scripts\python.exe -m mypy src`
- Manual checks: `.\.venv\Scripts\python.exe -m pip install -e .` exits 0 and `.\.venv\Scripts\python.exe -c "import assistant"` exits 0; `git status` shows `.env`, `.venv/` and `sandbox/` as not untracked (US-3).
- No fake LLM client is needed yet (no LLM code).

### Definition of Done

All 12 functional requirements in the spec hold, the four gates are green, `sandbox/` samples exist locally, and `README.md` has the setup and recreate-snippet. No secret in any committed file.

### Milestones

1. **M1** (1.5 h): venv, `requirements.txt`, `requirements-dev.txt`, installs verified.
2. **M2** (1.5 h): `pyproject.toml`, `__init__.py`, editable install, import check.
3. **M3** (1 h): `.env.example`, `.gitignore`, `test_package.py`, four gates green.
4. **M4** (0.5 h): `sandbox/` samples, README setup and recreate-snippet.

## Notes

### `pyproject.toml` (from `context/code-build.md` section 4)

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

[tool.ruff.format]
exclude = ["*.md"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "S", "T20"]

[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]
"src/assistant/cli.py" = ["T201"]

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

### Boundaries and constraints

- **Venv only**: every command goes through `.\.venv\Scripts\python.exe -m <tool>`. The sole global call is `python -m venv .venv`. The `guard-python-env.py` hook denies anything else. Never activate the venv (avoids PowerShell execution policy).
- **Minimal dependencies**: `requirements.txt` holds only `python-dotenv`. The validation library (jsonschema or pydantic) and the LLM provider library are added by the spec that first needs them (07 and 13). This follows `.claude/rules/build.md` and overrides roadmap subtask 1.1.1, which lists a validation library here (contradiction flagged in spec section 10).
- **No `graphify`** in `requirements-dev.txt` here; adding it is a separate decision for the user.
- **Versions**: latest stable at implementation time, recorded with `==`.
- **`.env`**: copy `.env.example` to `.env` only if `.env` does not exist; never overwrite. Never put a real key in any committed file.
- **`sandbox/`**: throwaway, git-ignored. No code may assume it exists; tests use `tmp_path`.
- **Ruff and Markdown**: `[tool.ruff.format] exclude = ["*.md"]` keeps the context docs as written.
- **Performance**: setup under 5 minutes; empty gate run under 30 seconds.
- **Git**: stage explicit paths only (never `git add .` or `-A`); never stage `.venv/`, `.env`, caches, `graphify-out/` or `sandbox/`. Ask before committing; Conventional Commits (for example `chore: add environment and tooling`).
- **Out of scope**: application code beyond `__init__.py`, CI, Docker, pre-commit hooks, choosing the LLM or validation library.
- **Stale docs**: `context/coding-standards.md`, `context/project-structure.md`, `context/ai-interaction.md` and `.claude/rules/python-standards.md` still describe project 02; they do not affect this feature, and the overview wins on any conflict.

## History

<!-- Completed features are appended here -->
