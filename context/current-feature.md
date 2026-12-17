# Current Feature: path-guard

## Status

In Progress

## Goals

Source spec: `context/specs/05-path-guard.md` (roadmap Sprint 2 > Task 2.2, branch `feature/path-guard`, est. 8 h). Merge together with spec 06 (hostile-path tests).

Build the single gate between a model-supplied string and a real filesystem `Path`. Every file tool (specs 09 to 11) calls it; nothing else turns a model string into a `Path`.

### Deliverables

1. `src/assistant/tools/__init__.py` (new, empty package marker; the `tools/` folder does not exist yet).
2. `src/assistant/tools/_sandbox.py` (new). Imports only `assistant.errors` and the standard library.
3. `tests/test_sandbox_guard.py` (new). Smoke tests for the happy paths and the four user stories. The full hostile-path suite belongs to spec 06, so do not build it here.
4. `README.md`: add the check-then-use race to the "known limits" notes (spec section 9).

### Key signatures

```python
RESERVED_NAMES: frozenset[str]   # CON PRN AUX NUL COM1-COM9 LPT1-LPT9, stored uppercase
MAX_NAME_LENGTH: int = 255

def resolve_in_sandbox(root: Path, user_path: str) -> Path: ...
def validate_new_name(name: str) -> str: ...
def display_path(root: Path, path: Path) -> str: ...
```

`SandboxError` already exists in `src/assistant/errors.py:24` (`SandboxError(ToolError)`). Callers pass `root` from `Settings.sandbox_root` (`src/assistant/config.py:28`, already resolved and validated).

### Behaviour of `resolve_in_sandbox` (spec requirements 1 to 6, 10, 11)

1. Reject: empty or whitespace-only; contains `\x00`; absolute (`Path.is_absolute()` or leading `/` or `\`); drive-relative (`C:foo`); UNC (`\\server\share`).
2. Check every component (split on both `/` and `\`): reserved device name (case-insensitive, with or without extension), contains `:`, ends with `.` or space.
3. `resolved_root = root.resolve()` (do not trust the caller), `resolved = (resolved_root / user_path).resolve()`.
4. Require `resolved == resolved_root or resolved.is_relative_to(resolved_root)`. Never a string-prefix comparison.
5. A path that does not exist yet is allowed if the resolved form is inside the root (`resolve()` non-strict).
6. `OSError` from `resolve()` becomes `SandboxError("invalid path")`.
7. No I/O except `resolve()`.

### Errors

Only `SandboxError`, raised to the tool layer. The dispatcher (spec 09 onward) catches it and returns its text to the model as an observation. Messages are fixed strings and never contain an absolute host path or the root's location.

| Situation | Message |
|---|---|
| empty, whitespace, `\x00`, reserved name, `:`, trailing dot or space, `OSError` | `"invalid path"` |
| absolute, drive-relative, UNC | `"absolute paths are not allowed"` |
| resolves outside the root (also `display_path` given a path outside the root) | `"path is outside the sandbox"` |
| any `validate_new_name` failure | `"invalid file name"` |

The spec only fixes three example strings. The mapping above is my choice, so confirm or adjust it before `start`.

### Tool schema

Not applicable. This feature adds a helper module, not a registered tool.

### Test scenarios (offline, no LLM; use the `sandbox` fixture from `tests/conftest.py`)

- US-1: `../secret.txt` raises `SandboxError("path is outside the sandbox")`; `sandbox.assert_unchanged(before)` passes.
- US-2: `archive/old-notes.txt` returns the absolute resolved `Path`, including when the file does not exist yet.
- US-3: a directory symlink or junction inside the root pointing at the outside folder, then `link/secret.txt` raises `SandboxError`. Skip the test cleanly if symlink creation is not permitted (`OSError` on Windows without Developer Mode); the full link suite is spec 06.
- US-4: `validate_new_name("..\\evil.txt")` raises `SandboxError("invalid file name")`.
- Accepted: `./notes.txt`, `archive/../notes.txt`, `archive/` (trailing separator), a leading-dot name such as `.hidden`.
- Rejected: `""`, `"   "`, `"a\x00b"`, `"C:foo"`, `"\\\\server\\share"`, `"/etc/passwd"`, `"CON"`, `"nul.txt"`, `"archive/COM1"`, `"file.txt:stream"`, `"name."`, `"name "`.
- `display_path`: nested path gives `archive/old-notes.txt`; the root gives `.`; the result never contains a drive letter or a backslash.
- `validate_new_name`: accepts `report.txt` and `.hidden`; rejects `""`, `.`, `..`, each of `/ \ \x00 : < > " | ? *`, `CON`, `con.txt`, a trailing dot or space, and a 256-character name; accepts a 255-character name.
- Message hygiene: for every rejection above, `str(exc)` contains neither `str(root)` nor `str(tmp_path)`.

## Notes

### Boundaries

- `tools/_sandbox.py` imports only `assistant.errors` and the standard library. It must not import `config`, `models`, or any other tool module.
- Dependency direction: `errors` <- `_sandbox` <- tools (specs 09 to 11). Specs 09, 10 and 11 depend on this module; spec 06 tests it.
- No new dependencies, no timeouts or iteration limits apply. Performance target: under 5 ms for 20 components.
- Enforcement strategy is Option A (path checks only), recorded in `docs/sandbox-decision.md`.

### Implementation traps to handle (from reading the spec)

- `.` and `..` end with a dot. The "trailing dot" rule (requirement 5) must skip these two components, otherwise `./notes.txt` and `archive/../notes.txt` would be refused, which section 9 says to accept. In `validate_new_name`, `.` and `..` are rejected explicitly.
- On Windows `Path("/etc/passwd").is_absolute()` is `False` (rooted, no drive), hence the explicit leading `/` or `\` check. Use `PureWindowsPath(user_path)` for the drive and UNC checks on every platform so behaviour is the same everywhere (spec section 4, Portability): its `.drive` is non-empty for both `C:foo` and `\\server\share`.
- Split components on both `/` and `\` yourself rather than relying on `Path.parts`, which is platform-dependent. Ignore empty components (trailing separator).
- Reserved-name test: take the component, strip the extension at the first dot (`con.tar.gz` is still `CON`), uppercase, look it up in `RESERVED_NAMES`.
- Resolve the root inside the function; do not trust `Settings.sandbox_root` even though spec 02 resolved it.
- `display_path` must not return an absolute path. If `path` is not under the root, raise `SandboxError("path is outside the sandbox")` instead of falling back to the absolute form. This choice is mine; the spec is silent on it.

### Known limit to record in README

After `resolve_in_sandbox` returns, a symlink could be swapped in before the caller uses the path (check-then-use race). Tools call the guard immediately before the single filesystem operation and use only the returned path. The remaining window is documented, not hidden. A malicious local user who can alter the sandbox during a run is a non-goal.

### Open questions (carried from the spec, no action needed)

- Symlinks that stay inside the sandbox are allowed.
- Windows 8.3 short names are not handled separately because `resolve()` expands them.
- `validate_new_name` and `display_path` live in `_sandbox.py` by inference (the structure file describes the module as the path guard only).

### Stale-docs warning

`.claude/rules/python-standards.md` and `context/coding-standards.md` still describe project 02. Follow `context/project-overview.md` and the generic rules there (type hints, `pathlib`, ruff line length 100, `mypy --strict` passing for this module).

## History

- **sandbox-enforcement-decision** (2026-12-17): Documented sandbox enforcement decision (Option A: path checks only) in `docs/sandbox-decision.md` and resolved the open question in `context/project-overview.md` and `context/project-structure.md`.
- **shared-types-and-test-harness** (2026-12-17): Added frozen shared dataclasses (`src/assistant/models.py`), `FakeLLM` and `assert_history_valid` (`tests/fakes.py`), `Sandbox` fixture (`tests/conftest.py`), and offline unit tests (`tests/test_models.py`, `tests/test_fakes.py`, `tests/test_sandbox_fixture.py`).
- **errors-and-configuration** (2026-12-17): Added typed `AssistantError` hierarchy (`src/assistant/errors.py`), frozen `Settings` and `load_settings` with `.env` loading and sandbox root validation (`src/assistant/config.py`), and offline unit tests (`tests/test_errors.py`, `tests/test_config.py`).
- **environment-and-tooling** (2026-12-17): Set up `.venv`, pinned `requirements.txt` and `requirements-dev.txt`, `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, `.gitignore`, local `sandbox/` samples, and `README.md` setup instructions.
