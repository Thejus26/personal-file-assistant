# 05. Path Guard

- **Roadmap source**: `spec-roadmap.md`, Sprint 2 > Task 2.2 (subtasks 2.2.1 to 2.2.5)
- **Branch**: `feature/path-guard`
- **Estimate**: 8 h
- **Status**: Not started

## 1. Overview

Build the single gate between a model-supplied string and a real filesystem path: `tools/_sandbox.py`. Every file tool calls it, and nothing else turns a model string into a `Path`. It also provides the validator for a new file name (used by rename) and a helper that shows paths relative to the sandbox root.

Business value: this is the core learning goal of the project, "giving agents real permissions safely". An agent that can rename files is only safe if it cannot reach files outside its folder.

Relation to the roadmap: second task of Sprint 2. Specs 09, 10 and 11 depend on it. Spec 06 proves it. Merge specs 05 and 06 together.

## 2. Goals and Non-Goals

**Goals**
- One function that returns a safe `Path` or raises `SandboxError`.
- A name validator and a display helper.
- Error messages that never reveal host paths.

**Non-goals**
- The decision on enforcement strategy (spec 04; option A is assumed).
- The tools themselves (specs 09 to 11).
- Hostile-path tests (spec 06).
- Protection against a malicious local user who can alter the sandbox while the agent runs (see the race note in section 9).

## 3. Functional Requirements

1. `resolve_in_sandbox(root: Path, user_path: str) -> Path` lives in `src/assistant/tools/_sandbox.py`, which imports only `errors` and the standard library.
2. It raises `SandboxError` for: an empty or whitespace-only string; a string containing `\x00`; an absolute path (`Path.is_absolute()` or a leading `/` or `\`); a drive-relative path (`C:foo`); a UNC path (`\\server\share`).
3. It joins the string onto `root`, resolves the result with `Path.resolve()` (collapsing `..`, following symlinks and junctions), and requires `resolved == root` or `resolved.is_relative_to(root)`. A string-prefix comparison is forbidden.
4. `root` is expected to be already resolved (spec 02). The function does not trust that: it resolves `root` again before comparing.
5. It raises `SandboxError` when any path component, compared case-insensitively, is a Windows reserved device name (`CON`, `PRN`, `AUX`, `NUL`, `COM1` to `COM9`, `LPT1` to `LPT9`), with or without an extension; contains `:` (alternate data stream); or ends with a dot or a space.
6. A path that does not exist yet is allowed (the tool decides whether existence is required), provided its resolved form is inside the root.
7. `validate_new_name(name: str) -> str` returns the name when it is a plain file name and raises `SandboxError` when it is empty, contains `/`, `\`, `\x00`, `:`, `<`, `>`, `"`, `|`, `?` or `*`, equals `.` or `..`, is a reserved device name, or ends with a dot or space. It also rejects names longer than 255 characters.
8. `display_path(root: Path, path: Path) -> str` returns the path relative to the root with forward slashes (`archive/old-notes.txt`), or `.` for the root itself. It never returns an absolute path.
9. `SandboxError` messages use fixed wording and never include an absolute host path. Examples: `"path is outside the sandbox"`, `"absolute paths are not allowed"`, `"invalid file name"`.
10. An `OSError` raised by `resolve()` (for example a path that is too long) is converted to `SandboxError("invalid path")`.
11. The guard performs no I/O except `resolve()`: it never creates, reads or opens a file.

## 4. Non-Functional Requirements

- **Security**: no code path returns a path whose resolved form lies outside the root; no `SandboxError` text reveals the root's location.
- **Performance**: one call completes in under 5 ms for a path of up to 20 components.
- **Portability**: behavior is defined for Windows; on other systems the Windows-only checks (reserved names, `:`) still apply, for consistent results.
- **Typing**: `mypy --strict` passes.

## 5. User Stories

**US-1: Traversal refused**
- Given a sandbox root and a secret file beside it
- When the model asks for `../secret.txt`
- Then `SandboxError("path is outside the sandbox")` is raised and the secret is unchanged.

**US-2: Valid nested path**
- Given the file `archive/old-notes.txt` in the sandbox
- When the model asks for that path
- Then the function returns its absolute resolved `Path`.

**US-3: Link escape refused**
- Given a symlink inside the sandbox pointing to the outside folder
- When the model asks for `link/secret.txt`
- Then `SandboxError` is raised.

**US-4: Safe new name**
- Given a rename to `..\evil.txt`
- When `validate_new_name` runs
- Then it raises `SandboxError("invalid file name")`.

## 6. Dependencies

- Spec 02 (`SandboxError`, validated root), spec 04 (decision: path checks only).
- Libraries: standard library only.

## 7. Data Model and Key Entities

No persistent data. Key constants: `RESERVED_NAMES` (frozenset of the device names above), `MAX_NAME_LENGTH = 255`.

## 8. Interface Contracts

```python
def resolve_in_sandbox(root: Path, user_path: str) -> Path: ...
def validate_new_name(name: str) -> str: ...
def display_path(root: Path, path: Path) -> str: ...
```

Errors: `SandboxError` only. Callers pass `root` from `Settings.sandbox_root`.

## 9. Edge Cases and Error Handling

- **Check-then-use race**: after `resolve_in_sandbox` returns, a link could be swapped in before the caller uses the path. The tools call the guard immediately before the single filesystem operation and use only the returned path. The remaining window is recorded in `README.md` as a known limit (no hidden failure).
- **Case-insensitive file systems**: `resolve()` returns the on-disk case; `is_relative_to` is applied to resolved paths so case differences in input do not matter.
- **Trailing separator** (`archive/`): accepted and normalised.
- **Dot segments inside the sandbox** (`./notes.txt`, `archive/../notes.txt`): accepted when the result stays inside.
- **Hidden `.` leading names** are valid file names.

## 10. Open Questions and Assumptions

- **Assumption**: placing `validate_new_name` and `display_path` in `_sandbox.py` is inferred (the structure file describes the module as the path guard only).
- **Open**: whether symlinks that stay inside the sandbox should be allowed at all, or refused outright for simplicity. This spec allows them.
- **Open**: whether Windows 8.3 short names (`PROGRA~1`) need extra handling; `resolve()` expands them, so none is added.

## 11. Milestones

1. **M1** (1.5 h): input rejection (requirement 2).
2. **M2** (1.5 h): join, resolve and contain (requirements 3, 4, 6, 10).
3. **M3** (2 h): symlink and junction handling (covered by the resolve step; verified with spec 06's link tests).
4. **M4** (1.5 h): Windows name checks (requirement 5).
5. **M5** (1.5 h): `validate_new_name`, `display_path` and message wording (requirements 7 to 9).
