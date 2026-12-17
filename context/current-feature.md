# Current Feature: sandbox-enforcement-decision

## Status

In Progress

## Goals

Source spec: `context/specs/04-sandbox-enforcement-decision.md` (roadmap Task 2.1, subtasks 2.1.1 to 2.1.2, estimate 2 h, branch `feature/sandbox-decision`).

Documentation-only feature. **No Python code, no tests, no new dependencies.** It settles overview open question 1 ("How to enforce the sandbox") so spec 05 (path guard) can start.

### Deliverables

1. **`docs/sandbox-decision.md`** (new; `docs/` does not exist yet, create it). Required headings, in this order:
   `Context`, `Options`, `Threat comparison`, `Decision`, `Accepted risks`, `Consequences for the code and tests`.
   - **Options**: **A** path checks only (guard in code, as in spec 05); **B** path checks plus an OS-level restriction (restricted account, container or job object).
   - **Threat comparison**: one table row per threat, with a covered/how column for each option:
     1. `..` traversal
     2. absolute paths
     3. symlinks and junctions
     4. Windows name tricks (reserved names, alternate data streams)
     5. check-then-use races
     6. a bug in the guard itself
     7. a bug in a tool that bypasses the guard
     8. effort to build and test
     9. portability across Windows and Linux
   - **Decision**: option **A** (assumed outcome, spec requirement 5). Reasons in **at most five sentences**. Include the decision date (2026-12-17) and a **"Revisit when"** line (for example "if the project starts executing user-supplied code").
   - **Accepted risks**: the check-then-use race and a guard bug, written as accepted and mitigated by spec 06 (hostile-path tests) and spec 12 (least-privilege tool set). State plainly the threats option A does not cover.
   - **Consequences for the code and tests**: spec 05 requirements trace to table rows (name the row for each); `tools/_sandbox.py` stays the single gate; `tests/test_sandbox.py` covers `..`, absolute, symlink, junction, drive letters, ADS, reserved names.
   - Because the decision is A, requirement 8 (list what a new spec for B must cover) is **not** needed, but add one short "if B is ever chosen" note so the reversal path is clear.
2. **`context/project-overview.md`** line 47: change the open question "How to enforce the sandbox: ..." to **Resolved**, with a pointer to `docs/sandbox-decision.md` and the chosen option (A, path checks only; affects `tools/_sandbox.py`).
3. **`context/project-structure.md`** section 6 (lines 201-202): remove the "How to enforce the sandbox" bullet from the open-decisions list (decision is A, so no new module or component is added). Leave the other three bullets untouched.

### Verification (no pytest needed)

- Manual read: every required heading present; the table has all nine threat rows; the Decision reasons are at most five sentences; each claim names a threat.
- Every OS-level claim (Windows junctions, ADS, reserved names, job objects, restricted accounts) is checked against official documentation via `/research` before it is written, or is marked **unverified** or removed.
- Both context files point to `docs/sandbox-decision.md` and no longer list the question as open.
- `git status` shows only the three files above (plus `context/current-feature.md`).

### Key Signatures / Errors / Tool Schema / Test Scenarios

Not applicable (no code). For spec 05 context only: `SandboxError` (subclass of `AssistantError`, from spec 02) is the error the guard will raise, and `resolve_in_sandbox(root, user_path)` is the planned entry point. Neither is written in this task.

## Notes

- **Boundaries**: touches only `docs/` and `context/`. Does not touch `src/` or `tests/`. No graphify query was run: `graphify-out/graph.json` does not exist.
- **Dependencies**: spec 02 (sandbox root, `SandboxError`) is done. Spec 05 and spec 06 depend on this decision.
- **Traceability**: the table rows are the source for spec 05 requirements; keep row names stable and reuse them verbatim in spec 05 and spec 06.
- **Honesty**: threats option A does not cover (race, guard bug, tool bypass) must be written as not covered, with the mitigation named.
- **Edge cases (spec section 9)**: record the decision date and a "Revisit when" line; remove or mark unverified any OS capability that cannot be confirmed on Windows 11 Home; spec 23 reconciles document and code after implementation.
- **Open (from spec section 10)**: whether the learner wants option B as an extra learning step after the project is otherwise complete. Mention it under "Revisit when".
- **Milestones**: M1 (1.5 h) comparison table and decision text; M2 (0.5 h) update the two context files.
- **Stale docs**: `project-structure.md` is partly stale (see CLAUDE.md), but its section 6 is already written for this project, so only the one bullet changes.

## History

- **shared-types-and-test-harness** (2026-12-17): Added frozen shared dataclasses (`src/assistant/models.py`), `FakeLLM` and `assert_history_valid` (`tests/fakes.py`), `Sandbox` fixture (`tests/conftest.py`), and offline unit tests (`tests/test_models.py`, `tests/test_fakes.py`, `tests/test_sandbox_fixture.py`).
- **errors-and-configuration** (2026-12-17): Added typed `AssistantError` hierarchy (`src/assistant/errors.py`), frozen `Settings` and `load_settings` with `.env` loading and sandbox root validation (`src/assistant/config.py`), and offline unit tests (`tests/test_errors.py`, `tests/test_config.py`).
- **environment-and-tooling** (2026-12-17): Set up `.venv`, pinned `requirements.txt` and `requirements-dev.txt`, `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, `.gitignore`, local `sandbox/` samples, and `README.md` setup instructions.
