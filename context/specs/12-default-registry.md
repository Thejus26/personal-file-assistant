# 12. Default Registry

- **Roadmap source**: `spec-roadmap.md`, Sprint 3 > Task 3.6 (subtasks 3.6.1 to 3.6.2)
- **Branch**: `feature/default-registry`
- **Estimate**: 2 h
- **Status**: Not started

## 1. Overview

One factory function builds the registry with exactly the three file tools, bound to the sandbox root and the configured caps. The CLI imports only this function from `tools`. A test locks the tool set so no one can add a delete, write or execute capability by accident.

Business value: least privilege is enforced by a test, not by good intentions.

Relation to the roadmap: last task of Sprint 3. Used by specs 19 to 22.

## 2. Goals and Non-Goals

**Goals**
- A single wiring point for the tools.
- A test that fails if the tool set changes or if forbidden filesystem calls appear in the tools.

**Non-goals**
- Adding new tools.
- Building the LLM client or the agent (specs 13 and 14).

## 3. Functional Requirements

1. `tools/__init__.py` exposes `build_default_registry(settings: Settings, confirm_rename: ConfirmRename | None = None) -> ToolRegistry`.
2. It creates a `ToolRegistry` and registers, in this order: `list_files` (with `settings.sandbox_root`, `settings.max_list_entries`), `read_file` (with `settings.sandbox_root`, `settings.max_read_bytes`, `settings.max_file_chars`), `rename_file` (with `settings.sandbox_root`, `confirm_rename`).
3. The returned registry's `names()` equals `("list_files", "read_file", "rename_file")`.
4. Every registered schema's `parameters` is a valid JSON schema of type `object` with `additionalProperties: false`.
5. `tools/__init__.py` imports only from `tools.registry`, the three tool modules, `config`, `models` and the standard library. It does not import `agent` or `llm`.
6. `tests/test_default_registry.py` asserts: the exact tool names; valid schemas; no name contains `delete`, `remove`, `write`, `create`, `exec`, `run` or `move`; and that calling `execute("list_files", {})` on a `sandbox` fixture works end to end.
7. A static test reads every `.py` file under `src/assistant/` as text and fails if any of these strings appears outside comments: `os.remove`, `os.unlink`, `.unlink(`, `os.rmdir`, `.rmdir(`, `shutil.rmtree`, `shutil.move`, `Path.replace`, `.write_text(`, `.write_bytes(`, `os.system`, `subprocess`, `eval(`, `exec(`. The plain `.replace(` method is not scanned, because `str.replace` is legitimate; `Path.replace` is covered by a reviewer's check of the rename tool (spec 11 requirement 14).
8. The static test also fails if `open(` appears with a write mode (`"w"`, `"a"`, `"x"`, `"r+"`, `"wb"`, `"ab"`).

## 4. Non-Functional Requirements

- **Security**: the tool set is closed; adding a tool requires editing this spec and the test.
- **Performance**: building the registry takes under 20 ms.
- **Maintainability**: the static test lists its forbidden patterns in one constant, with a comment saying why each is forbidden.

## 5. User Stories

**US-1: Wire the tools**
- Given validated `Settings`
- When the CLI calls `build_default_registry(settings, confirm)`
- Then it receives a registry holding exactly the three tools.

**US-2: Capability creep caught**
- Given a developer adds a `delete_file` tool and registers it
- When the test suite runs
- Then `test_default_registry.py` fails.

## 6. Dependencies

- Specs 02 (`Settings`), 07 (registry), 09, 10, 11.
- Libraries: standard library.

## 7. Data Model and Key Entities

No entities. `ConfirmRename = Callable[[str, str], bool]` is defined in `tools/rename_file.py` and re-exported here.

## 8. Interface Contracts

```python
def build_default_registry(
    settings: Settings,
    confirm_rename: ConfirmRename | None = None,
) -> ToolRegistry: ...
```

## 9. Edge Cases and Error Handling

- A `Settings` whose sandbox root no longer exists at call time: the tools fail per call with `ToolExecutionError`; the factory does not re-validate (spec 02 does that at load time).
- Building the registry twice returns two independent registries (no module-level state).
- The static test ignores `tests/` and files outside `src/assistant/`.

## 10. Open Questions and Assumptions

- **Contradiction flagged**: the structure file shows `build_default_registry(sandbox_root)` and the roadmap repeats it; the tools also need the size caps, so this spec takes `Settings` instead. Update `project-structure.md` when implementing.
- **Assumption**: the static test is a pragmatic guard, not a proof; code review remains necessary.

## 11. Milestones

1. **M1** (1 h): the factory and its wiring test.
2. **M2** (1 h): the least-privilege tests (tool names, static forbidden-call scan).
