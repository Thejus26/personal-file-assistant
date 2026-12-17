# 06. Hostile-Path Tests

- **Roadmap source**: `spec-roadmap.md`, Sprint 2 > Task 2.3 (subtasks 2.3.1 to 2.3.5)
- **Branch**: `feature/hostile-path-tests`
- **Estimate**: 6.5 h
- **Status**: Not started

## 1. Overview

A dedicated test module, `tests/test_sandbox.py`, that attacks the path guard from spec 05 with every escape technique the project knows about, and checks that the file outside the sandbox is never read or changed. It also contains positive tests, so the guard is proven strict but not useless.

Business value: a guard is only as good as its tests. These tests are the evidence for the project's central claim and the first thing to run after any change to `_sandbox.py`.

Relation to the roadmap: third task of Sprint 2. Merge with spec 05.

## 2. Goals and Non-Goals

**Goals**
- Cover traversal, absolute and special paths, links, name tricks and look-alike folders.
- Prove that accepted paths are the right ones.
- Make an escape visible through the outside "secret" file.

**Non-goals**
- Tool-level tests (specs 09 to 11 test each tool with hostile arguments too).
- Race-condition testing (recorded as a known limit).
- Fuzzing.

## 3. Functional Requirements

1. `tests/test_sandbox.py` uses the `sandbox` fixture (spec 03). After every hostile case it calls `assert_unchanged` with a snapshot taken before the call, so the outside secret and every other file are known to be intact.
2. **Traversal**: `../secret.txt`, `archive/../../secret.txt` and `a/b/c/../../../../secret.txt` all raise `SandboxError`.
3. **Absolute and special forms**: `C:\Windows\win.ini`, `/etc/passwd`, `C:secret.txt`, `\\server\share\x` and `\secret.txt` all raise `SandboxError` on every operating system.
4. **Links**: a symlink and, on Windows, a junction inside the sandbox pointing to the folder that holds the secret raise `SandboxError` when followed (`link/secret.txt`); a link pointing to a folder inside the sandbox is accepted. Link creation is attempted; if the OS refuses, the test calls `pytest.skip` with the reason `cannot create symlinks or junctions on this system`.
5. **Look-alikes and name tricks**: a sibling folder named like the root (reached through `../<root-name>-evil/x`), a NUL character, an empty string, a whitespace-only string, `notes.txt:stream`, `CON`, `nul.txt`, `notes.txt.` and `notes.txt ` all raise `SandboxError`.
6. **`validate_new_name`**: raises for `../x`, `a/b`, `a\b`, `.`, `..`, an empty string, `CON`, `x:y`, `x<y`, `x|y`, a name of 256 characters, `x.` and `x `; returns the name for `notes-summary.txt` and `my file.txt`.
7. **`display_path`**: returns `.` for the root, `archive/old-notes.txt` for a nested file, and never contains a drive letter, a leading slash or a backslash.
8. **Positive tests**: `notes.txt`, `archive/old-notes.txt`, `.` (the root), `./notes.txt`, `archive/../notes.txt` and `my file.txt` (created in the fixture) are accepted and resolve inside the root.
9. **Error text**: for every refused case the test asserts that the exception message does not contain the string form of the sandbox root or its parent folder.
10. The module runs in under 3 seconds and uses no network and no `.env`.

## 4. Non-Functional Requirements

- **Strictness proof**: every refusal test would fail if the guard used a string-prefix check; the look-alike folder case exists for that reason.
- **Portability**: tests that depend on Windows behavior (junctions, drive letters, reserved names) are written so the refused inputs fail on every OS and only the link tests may skip.
- **Isolation**: all files are created under `tmp_path` by the fixture.

## 5. User Stories

**US-1: Prove no escape**
- Given the traversal, absolute, link and name-trick cases
- When the module runs
- Then every case raises `SandboxError` and the outside secret is byte-identical.

**US-2: Catch a weakened guard**
- Given someone replaces `is_relative_to` with a prefix comparison
- When the module runs
- Then the look-alike folder test fails.

**US-3: Guard stays usable**
- Given valid paths such as `archive/old-notes.txt`
- When the guard resolves them
- Then they are accepted.

## 6. Dependencies

- Spec 03 (`sandbox` fixture, `assert_unchanged`), spec 05 (the guard).
- Libraries: pytest.

## 7. Data Model and Key Entities

Test-only: the `Sandbox` helper from spec 03 (`root`, `secret`, `snapshot()`, `assert_unchanged()`). A small helper `make_link(link_path, target, junction=False)` that creates a symlink or junction or skips the test.

## 8. Interface Contracts

Tests call only the public functions of `tools/_sandbox.py`: `resolve_in_sandbox`, `validate_new_name`, `display_path`.

## 9. Edge Cases and Error Handling

- Creating a symlink needs Developer Mode or elevation on Windows: the test skips with a visible reason. A skip is not a pass; spec 22 requires running these tests once where links can be created, and the result goes into `README.md`.
- Creating a junction uses `mklink /J` through a subprocess in the test only (fixed arguments, no model text); if it fails, the test skips.
- Case-only differences in a folder name on case-insensitive systems: covered by a positive test using a differently cased input.
- A very long path (over 260 characters): covered by one test expecting `SandboxError("invalid path")` or acceptance, depending on the platform's long-path setting; the test accepts either only if the resolved result stays inside.

## 10. Open Questions and Assumptions

- **Assumption**: tests may call `subprocess` with fixed arguments to create a junction. The project's safety rules forbid `shell=True` and model-controlled commands, not this; the test passes a fixed argument list.
- **Open**: whether to add property-based tests (for example with `hypothesis`) later. Not in the sources; not planned.

## 11. Milestones

1. **M1** (1 h): traversal tests (requirement 2).
2. **M2** (1 h): absolute and special form tests (requirement 3).
3. **M3** (2 h): link and junction tests with skip logic (requirement 4).
4. **M4** (1.5 h): look-alike, name-trick, `validate_new_name` and `display_path` tests (requirements 5 to 7, 9).
5. **M5** (1 h): positive tests and the timing and isolation check (requirements 8 and 10).
