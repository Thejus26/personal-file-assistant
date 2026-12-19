# 01. Environment and Tooling

- **Roadmap source**: `spec-roadmap.md`, Sprint 1 > Task 1.1 (subtasks 1.1.1 to 1.1.5)
- **Branch**: `feature/environment-and-tooling`
- **Estimate**: 4.5 h
- **Status**: Not started

## 1. Overview

Create the reproducible, project-local Python environment and the tool settings every later spec relies on (pytest, ruff, mypy). Nothing else in the project can pass a quality gate until this exists. It also creates the throwaway `sandbox/` folder that manual runs use, so real files are never at risk during development.

Business value: a fresh clone reaches a green, empty baseline in one pass, and the rules in `.claude/rules/build.md` (venv only, pinned dependencies, secrets out of git) hold from the first commit.

Relation to the roadmap: first task of Sprint 1. Every other spec depends on it.

## 2. Goals and Non-Goals

**Goals**
- A documented, repeatable setup from a clean clone.
- Pinned runtime and dev requirements.
- One `pyproject.toml` holding ruff, mypy and pytest settings.
- A safe `.env.example` and `.gitignore`.
- The four quality gates running green on an empty package.

**Non-goals**
- Any application code beyond `src/assistant/__init__.py`.
- CI, Docker, pre-commit hooks.
- Choosing the LLM provider library or the argument-validation library (specs 07 and 13 add them).

## 3. Functional Requirements

1. `python -m venv .venv` creates the environment, and the two install commands in `context/code-build.md` section 2 succeed in it on Python 3.10 or newer on Windows 11.
2. `requirements.txt` pins every package with `==`. At this stage it contains only `python-dotenv`. Other runtime libraries are added by the spec that first needs them.
3. `requirements-dev.txt` pins `pytest`, `ruff` and `mypy` with `==`.
4. `pyproject.toml` contains the tables shown in `context/code-build.md` section 4: `[build-system]`, `[project]` (name `personal-file-assistant`, `requires-python = ">=3.10"`), `[tool.setuptools.packages.find]` (`where = ["src"]`), `[tool.ruff]` (line length 100, target `py310`), `[tool.ruff.lint]` (`E, F, I, B, UP, S, T20`), per-file ignores (`tests/**`: `S101, S105, S106`; `src/assistant/cli.py`: `T201`), `[tool.mypy]` (`strict = true`) and `[tool.pytest.ini_options]` (`addopts = "-m 'not live' --strict-markers"`, marker `live`).
5. `src/assistant/__init__.py` exists with a module docstring.
6. `.\.venv\Scripts\python.exe -m pip install -e .` succeeds and `.\.venv\Scripts\python.exe -c "import assistant"` exits 0.
7. `.env.example` contains exactly the placeholders `LLM_API_KEY=your-key-here`, `MODEL_NAME=your-model-name`, `SANDBOX_DIR=sandbox`, and no real value.
8. `.gitignore` contains `.venv/`, `.env`, `sandbox/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.mypy_cache/`, `graphify-out/`.
9. `tests/__init__.py` and `tests/test_package.py` exist; the test imports `assistant` and asserts it has a docstring.
10. `sandbox/` exists locally with these throwaway files: `notes.txt` (a few lines of text), `meeting-2024-03.txt` (about 20 lines), `empty.txt` (0 bytes), `logo.bin` (bytes including `0x00`), and `archive/old-notes.txt`.
11. `README.md` documents the setup commands that worked and a short PowerShell snippet that recreates the `sandbox/` sample files.
12. All four gates exit 0: `pytest -q`, `ruff check .`, `ruff format --check .`, `mypy src`.

## 4. Non-Functional Requirements

- **Reproducibility**: installing from the two requirements files into a new venv gives the same versions each time.
- **Speed**: setup completes in under 5 minutes on a normal broadband connection; the empty gate run completes in under 30 seconds.
- **Security**: no secret appears in any committed file. The `guard-python-env.py` hook is not triggered by any documented command (all go through `.\.venv\Scripts\python.exe -m ...`).
- **Portability**: commands are PowerShell, per the project rules.

## 5. User Stories

**US-1: Set up from a clean clone**
- Given a fresh clone and Python 3.10+ installed globally
- When the developer runs the setup commands in `code-build.md` section 2
- Then `.venv` exists, dependencies are installed, and `import assistant` works.

**US-2: Green baseline**
- Given the environment from US-1
- When the developer runs the four gates
- Then each exits 0, with `test_package.py` as the only test.

**US-3: Secrets stay out of git**
- Given a developer who creates `.env` with a real key
- When they run `git status`
- Then `.env`, `.venv/` and `sandbox/` do not appear as untracked.

## 6. Dependencies

- None on other specs.
- External: Python 3.10+, PyPI access during install.
- Libraries: `python-dotenv`, `pytest`, `ruff`, `mypy` (exact versions chosen at implementation time and recorded in the requirements files).

## 7. Data Model and Key Entities

Not applicable. Files created: `requirements.txt`, `requirements-dev.txt`, `pyproject.toml`, `.env.example`, `.gitignore`, `src/assistant/__init__.py`, `tests/__init__.py`, `tests/test_package.py`, and the local-only `sandbox/` tree.

## 8. Interface Contracts

| Command (PowerShell, project root) | Expected result |
|---|---|
| `python -m venv .venv` | `.venv\Scripts\python.exe` exists |
| `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` | exit 0 |
| `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt` | exit 0 |
| `.\.venv\Scripts\python.exe -m pip install -e .` | exit 0 |
| `.\.venv\Scripts\python.exe -m pytest -q` | 1 passed, exit 0 |
| `.\.venv\Scripts\python.exe -m ruff check .` | exit 0 |
| `.\.venv\Scripts\python.exe -m ruff format --check .` | exit 0 |
| `.\.venv\Scripts\python.exe -m mypy src` | exit 0 |

## 9. Edge Cases and Error Handling

- **No tests collected**: pytest exits with code 5. `test_package.py` prevents this.
- **Ruff formatting Markdown code blocks**: newer ruff versions can format Python blocks in `.md` files; `[tool.ruff.format] exclude = ["*.md"]` keeps the context docs as written.
- **Python older than 3.10**: `pip install -e .` fails on `requires-python`; the README states the minimum.
- **PowerShell execution policy**: commands call `python.exe` directly and never activate the venv, so no script policy is involved.
- **Existing `.env`**: setup copies `.env.example` only if `.env` does not exist, and never overwrites.
- **`sandbox/` missing on a fresh clone**: it is git-ignored, so the README snippet recreates it; no code may assume it exists (tests use `tmp_path`).

## 10. Open Questions and Assumptions

- **Contradiction flagged**: roadmap subtask 1.1.1 lists "a validation library" as a runtime dependency in this task, but `.claude/rules/build.md` says to add a package only when the current feature needs it. This spec follows the rule: the library arrives with spec 07.
- Assumption: `graphify` is not added to `requirements-dev.txt` here. The graphify hook currently reports a missing graph; adding it is a separate decision for the user.
- **Deviation (review F1)**: `[tool.ruff]` also sets `extend-exclude = [".claude", ".agents"]`, so `ruff check .` and `ruff format --check .` skip the stdlib-only hook scripts. Without it both gates fail on those scripts.
- **Deviation (review F2)**: `.gitignore` keeps its earlier extra rules (`.env.*` with `!.env.example`, `*.egg-info/`, `*.pyc`, `build/`, `dist/`, the traces `.log` exception) in addition to the eight required entries.
- Assumption: the exact package versions are the latest stable at implementation time.

## 11. Milestones

1. **M1** (1.5 h): venv, `requirements.txt`, `requirements-dev.txt`, installs verified.
2. **M2** (1.5 h): `pyproject.toml`, `__init__.py`, editable install, import check.
3. **M3** (1 h): `.env.example`, `.gitignore`, `test_package.py`, four gates green.
4. **M4** (0.5 h): `sandbox/` samples, README setup and recreate-snippet.
