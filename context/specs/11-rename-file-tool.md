# 11. `rename_file` Tool

- **Roadmap source**: `spec-roadmap.md`, Sprint 3 > Task 3.5 (subtasks 3.5.1 to 3.5.6)
- **Branch**: `feature/rename-file-tool`
- **Estimate**: 8.5 h
- **Status**: Not started

## 1. Overview

The only tool that changes anything. It renames one existing file to a new plain name inside the same folder. It never overwrites, never moves a file to another folder, and (by decision) asks the user before acting.

Business value: it delivers the "rename" capability and is the sharpest test of the project's theme: an agent with a real permission must be unable to do more than that permission.

Relation to the roadmap: Task 3.5. Registered by spec 12; the confirmation prompt is supplied by the CLI (spec 19).

## 2. Goals and Non-Goals

**Goals**
- Rename within one folder, through the guard, with no overwriting.
- Fail safely with clear observations.
- Optional confirmation callback, owned by the caller.

**Non-goals**
- Moving, copying, deleting or creating files or folders; renaming folders.
- Bulk or pattern renames (the model issues one call per file).
- Undo.

## 3. Functional Requirements

**Decision (subtask 3.5.1)**
1. Confirmation is **required in the CLI**: the user sees `Rename '<old>' to '<new>'? [y/N]` and anything other than `y` or `yes` declines. This is an assumption (the overview leaves it open). The tool itself accepts an optional callback so tests and other callers can run without a prompt. If the decision is "no confirmation", requirements 9 and 10 are dropped and nothing else changes. The decision is recorded in `project-overview.md` and `project-structure.md` section 6.

**Tool**
2. `tools/rename_file.py` exposes `build_rename_file_tool(root: Path, confirm: Callable[[str, str], bool] | None = None) -> tuple[ToolSchema, ToolFunction]`. The callback receives the old and new display paths.
3. The schema is named `rename_file`. `parameters`: an object with required string properties `path` (`minLength` 1, `maxLength` 260) and `new_name` (`minLength` 1, `maxLength` 255), `additionalProperties: false`.
4. Steps, in this order, each failing with no change to the filesystem: (a) resolve `path` with `resolve_in_sandbox`; (b) it must exist, else `ToolExecutionError("file '<d>' not found")`; (c) it must be a regular file that is not a link, else `ToolExecutionError("'<d>' is not a regular file")`; (d) check `new_name` with `validate_new_name`; (e) build the target as the same parent folder plus `new_name` and pass it through `resolve_in_sandbox` again; (f) apply the clash rules; (g) confirm; (h) rename.
5. If `new_name` equals the current name exactly, raise `ToolExecutionError("the new name is the same as the current name")`.
6. Clash rule: if any other entry in the same folder has a name equal to `new_name` when compared with `casefold()`, raise `ToolExecutionError("'<new display>' already exists")`. This applies on every operating system, so behavior is the same on Windows and Linux.
7. A rename that changes only the case of the name (`notes.txt` to `Notes.txt`) is allowed, because the only entry matching is the source itself.
8. The rename uses `Path.rename`. Because that call can silently overwrite on some platforms, requirement 6 is mandatory and is the only protection; it has its own test with a pre-existing target whose bytes must be unchanged afterwards.
9. If `confirm` is not `None`, it is called after all checks pass and immediately before the rename. If it returns `False`, the tool returns `The user declined to rename '<old>' to '<new>'. Nothing was changed.` as a normal observation (not an error) and the file is untouched.
10. The callback is never called when an earlier check failed.
11. On success the observation is `Renamed '<old display>' to '<new name>'.`
12. An `OSError` during the rename is mapped to `ToolExecutionError("could not rename '<old display>'")` with the cause chained; the file is left as it was.
13. The tool logs one `INFO` line with the old and new display paths, both passed through `safe_log_text`.
14. The module contains no call to `os.remove`, `unlink`, `rmdir`, `shutil.move`, `Path.replace`, `write_text`, `write_bytes` or `open` with a write mode.
15. `tests/test_rename_file.py` covers: normal rename (old gone, new has the same bytes); case-only rename; same name; clash with an existing file; clash differing only by case; missing source; source is a folder; source is a link; `new_name` with `/`, `\`, `..`, `.`, empty, a reserved name, a trailing dot, an alternate-data-stream form; `path` escaping the sandbox; callback returning `False` (nothing changed); callback not called after a failed check; callback receiving display paths; `OSError` mapping (monkeypatched); and a `snapshot`/`assert_unchanged` check on the outside secret in every refused case.

## 4. Non-Functional Requirements

- **Safety**: after any refused or failed call, the sandbox contents are byte-identical to before; after a successful call, exactly one file changed name and no content changed.
- **Atomicity**: the rename is a single filesystem call; there is no copy-then-delete.
- **Performance**: a rename completes in under 50 ms (excluding the user's response time).
- **Least privilege**: no other mutating API is used (requirement 14), enforced by a static test in spec 12.

## 5. User Stories

**US-1: Rename a file**
- Given `meeting-2024-03.txt` exists and the user confirms
- When the model calls `rename_file` with `new_name` `2024-03-meeting-summary.txt`
- Then the file has the new name and the observation says `Renamed`.

**US-2: No overwrite**
- Given `notes.txt` and `Notes-old.txt` both exist
- When the model asks to rename `notes.txt` to `NOTES-OLD.TXT`
- Then the tool refuses with an `already exists` observation and both files are unchanged.

**US-3: No move out**
- Given the model sends `new_name` `../outside.txt`
- When the tool validates it
- Then `SandboxError` is raised and nothing changes.

**US-4: User says no**
- Given the user declines the prompt
- When the tool reaches the confirmation step
- Then the model receives the "user declined" observation and the file keeps its name.

## 6. Dependencies

- Specs 02, 03, 05 (`resolve_in_sandbox`, `validate_new_name`, `display_path`), 07, 08 (`safe_log_text`).
- Library: standard library.

## 7. Data Model and Key Entities

None persisted. The only state change is the file's name on disk.

## 8. Interface Contracts

Tool call: `rename_file({"path": "notes.txt", "new_name": "notes-summary.txt"})` returns `Renamed 'notes.txt' to 'notes-summary.txt'.`

Callback type: `ConfirmRename = Callable[[str, str], bool]`.

Errors: `SandboxError`, `ToolExecutionError`.

## 9. Edge Cases and Error Handling

- **Race**: another process creates the target between the clash check and the rename; on Windows `Path.rename` then fails with `FileExistsError` (mapped by requirement 12); on other systems it could overwrite. This window is recorded in `README.md` as a known limit.
- A target name that is valid but the file system refuses (for example characters Windows forbids such as `<`, `>`, `*`, `?`, `"`, `|`): `validate_new_name` also rejects these (spec 05, requirement 7).
- The source is open in another program: Windows raises `PermissionError`; mapped to the generic "could not rename" message.
- Renaming a hidden file or a file inside a nested folder works the same way.
- Very similar Unicode names (precomposed versus combining characters) are treated as different names; accepted.

## 10. Open Questions and Assumptions

- **Assumption**: confirmation is required in the CLI (requirement 1); overview open question 2.
- **Assumption**: case-insensitive clash detection on every OS resolves roadmap open question 9 in favor of consistency.
- **Open**: whether an extension change (`.txt` to `.exe`) should be restricted. Not in the sources; not restricted here.

## 11. Milestones

1. **M1** (1 h): decision recorded.
2. **M2** (2 h): validation steps (a) to (e) and the happy path.
3. **M3** (1.5 h): clash and same-name rules.
4. **M4** (1 h): missing source and non-regular source.
5. **M5** (1.5 h): confirmation callback.
6. **M6** (1.5 h): `tests/test_rename_file.py`.
