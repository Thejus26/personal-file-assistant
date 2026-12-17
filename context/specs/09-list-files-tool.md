# 09. `list_files` Tool

- **Roadmap source**: `spec-roadmap.md`, Sprint 3 > Task 3.3 (subtasks 3.3.1 to 3.3.4)
- **Branch**: `feature/list-files-tool`
- **Estimate**: 6 h
- **Status**: Not started

## 1. Overview

The first file tool: it lists the entries of the sandbox root or of a subfolder, so the model can discover which files exist before reading or renaming them.

Business value: it satisfies the "list" capability in the overview and teaches the pattern every tool follows (schema, bound arguments, guard first, bounded text output, failures as typed errors).

Relation to the roadmap: Task 3.3. Registered by spec 12.

## 2. Goals and Non-Goals

**Goals**
- List names, kinds and sizes in one folder, through the guard.
- Cap the output and treat an empty folder as a normal answer.
- Never follow a link out of the sandbox.

**Non-goals**
- Recursive listing, glob patterns, sorting options, file metadata other than size (none is in the sources).
- Reading file contents (spec 10).

## 3. Functional Requirements

1. `tools/list_files.py` exposes `build_list_files_tool(root: Path, max_entries: int) -> tuple[ToolSchema, ToolFunction]`.
2. The schema is named `list_files`, with a description telling the model it lists one folder inside the sandbox. `parameters`: an object with one optional string property `path` (`maxLength` 260, default `"."`), `additionalProperties: false`.
3. A missing `path` means the sandbox root (`"."`).
4. The path is resolved with `resolve_in_sandbox` before any filesystem call; a `SandboxError` propagates unchanged.
5. If the resolved path does not exist, raise `ToolExecutionError("folder '<display>' not found")`. If it is a file, raise `ToolExecutionError("'<display>' is a file, not a folder")`. `<display>` comes from `display_path`.
6. Entries are sorted: folders first, then files and links, each group alphabetically by case-folded name.
7. Each entry is one line: `[dir] name`, `[file] name (N bytes)`, or `[link] name`. Names are cleaned with `clean_text` rules for control and invisible characters (names containing a newline appear with the newline replaced by a space).
8. A symlink or junction is always shown as `[link] name`, never followed, with no size. An entry counts as a link when `is_symlink()` is true or when its resolved parent differs from the resolved listed folder (this catches junctions on Python 3.10).
9. The output starts with a header line `Contents of '<display>' (N entries):` where N is the total number of entries, then one line per shown entry.
10. At most `max_entries` entries are shown. When more exist, the last line is `... [N more entries not shown]`.
11. An empty folder returns exactly `The folder '<display>' is empty.`
12. If reading one entry's size fails with `OSError`, that entry is shown as `[file] name (size unknown)` and the listing continues.
13. The function never opens a file and never changes anything.
14. `tests/test_list_files.py` (uses the `sandbox` fixture) covers: root listing; subfolder (`archive`); empty folder; entry cap with the marker; a link pointing outside (shown as `[link]`, not followed); `path` that escapes (`../`), absolute, and a file; missing folder; a name containing a newline; and that the outside secret is unchanged.

## 4. Non-Functional Requirements

- **Security**: output contains only sandbox-relative display paths; no absolute host path ever appears; no link is followed.
- **Performance**: listing 200 entries completes in under 100 ms; listing a folder of 100,000 entries does not load all of them into the output (scan with `os.scandir`, stop collecting display lines at `max_entries`, still count the total).
- **Output size**: at most `max_entries` lines plus header and footer (under about 20 KB at the default of 200).

## 5. User Stories

**US-1: See what is there**
- Given a sandbox with `notes.txt`, `empty.txt` and a folder `archive`
- When the model calls `list_files` with no arguments
- Then the observation lists `[dir] archive` first, then both files with their sizes.

**US-2: Escape refused**
- Given the model calls `list_files` with `path` `../`
- When the tool runs
- Then a `SandboxError` is raised and nothing outside the sandbox is listed.

**US-3: Empty folder**
- Given an empty subfolder `drafts`
- When the model lists `drafts`
- Then it gets `The folder 'drafts' is empty.` as a normal observation.

## 6. Dependencies

- Specs 02 (`ToolExecutionError`, `SandboxError`), 03 (`ToolSchema`, test fixture), 05 (guard), 07 (`ToolFunction`), 08 (`clean_text`).

## 7. Data Model and Key Entities

Entry kinds: `dir`, `file`, `link`. An entry line is `[kind] name` plus `(N bytes)` for files. No persisted data.

## 8. Interface Contracts

Tool call: `list_files({"path": "archive"})` returns text:

```
Contents of 'archive' (2 entries):
[dir] 2023
[file] old-notes.txt (412 bytes)
```

Errors: `SandboxError`, `ToolExecutionError` (both turned into observations by the loop, spec 15).

## 9. Edge Cases and Error Handling

- Hidden files (names starting with `.`) are listed like any other entry.
- Permission denied on the folder: `ToolExecutionError("cannot list '<display>' (permission denied)")`.
- A folder changed during listing: entries that vanished are skipped silently; the count is the number actually seen.
- Name sorting uses `str.casefold()`; ties keep the on-disk order.
- A folder whose name is a Windows reserved name cannot be reached (the guard refuses it).
- Very long names are shown in full up to 255 characters; longer ones are cut with `...`.

## 10. Open Questions and Assumptions

- **Assumption**: the exact line format and header are chosen here; the sources only say "list".
- **Open**: whether nested listing should be possible in one call (the overview does not say). This spec lists one level; the model can call the tool again for a subfolder.
- **Open**: whether links should be hidden instead of shown as `[link]`.

## 11. Milestones

1. **M1** (2 h): schema, resolution and the listing function.
2. **M2** (1 h): cap, empty-folder reply, per-entry error handling.
3. **M3** (1.5 h): link handling.
4. **M4** (1.5 h): `tests/test_list_files.py`.
