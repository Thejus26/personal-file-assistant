# Current Feature: list-files-tool

## Status

In Progress

## Goals

Source spec: `context/specs/09-list-files-tool.md` (roadmap Sprint 3, Task 3.3). Branch: `feature/list-files-tool`. Estimate: 6 h.

The first file tool. It lists one folder (the sandbox root or a subfolder) so the model can discover files before reading or renaming them. It sets the pattern every later tool follows: schema, bound arguments, guard first, bounded text output, failures as typed errors.

### Deliverables

1. `src/assistant/tools/list_files.py`: `build_list_files_tool(root, max_entries)` returning `(ToolSchema, ToolFunction)`.
2. `tests/test_list_files.py`: uses the `sandbox` fixture, offline, no LLM.
3. No registration yet (spec 12 registers it). No new dependencies.

### Key signatures (verified in existing code)

```python
# src/assistant/tools/list_files.py  (new)
def build_list_files_tool(root: Path, max_entries: int) -> tuple[ToolSchema, ToolFunction]: ...

# existing, import these
from assistant.errors import SandboxError, ToolExecutionError         # both subclass ToolError
from assistant.models import ToolSchema                                # frozen dataclass: name, description, parameters
from assistant.tools.registry import ToolFunction                      # Callable[[dict[str, Any]], str]
from assistant.tools._sandbox import resolve_in_sandbox, display_path # (root, user_path) -> Path ; (root, path) -> str
from assistant.tools._text import clean_text                           # (text, max_chars) -> str
# config: DEFAULT_MAX_LIST_ENTRIES = 200 (src/assistant/config.py); the builder takes max_entries as an argument
```

### Behaviour (spec section 3)

- Missing `path` means `"."`. Resolve with `resolve_in_sandbox(root, path)` before any filesystem call; `SandboxError` propagates unchanged.
- Not found: `ToolExecutionError("folder '<display>' not found")`. A file: `ToolExecutionError("'<display>' is a file, not a folder")`. `<display>` comes from `display_path(root, resolved)`.
- Sort: folders first, then files and links, each group by `name.casefold()`; ties keep on-disk order.
- Lines: `[dir] name`, `[file] name (N bytes)`, `[link] name`; size failure gives `[file] name (size unknown)`.
- Header: `Contents of '<display>' (N entries):` where N is the total seen. Shown at most `max_entries`; if more, the last line is `... [N more entries not shown]` (N = total minus shown).
- Empty folder returns exactly `The folder '<display>' is empty.`
- Never opens a file, never changes anything.

### Tool schema

```python
ToolSchema(
    name="list_files",
    description="List the files and folders directly inside one folder of the sandbox "
                "(the sandbox root by default). Shows names, kinds and file sizes. "
                "Not recursive.",
    parameters={
        "type": "object",
        "properties": {
            "path": {"type": "string", "maxLength": 260, "default": "."},
        },
        "additionalProperties": False,
    },
)
```

Example: `list_files({"path": "archive"})` returns

```
Contents of 'archive' (2 entries):
[dir] 2023
[file] old-notes.txt (412 bytes)
```

### Errors

| Raised | When | Surfaced as |
|---|---|---|
| `SandboxError` | `..` escape, absolute path, bad/reserved name, link out of the sandbox (from the guard) | observation via the loop (spec 15) |
| `ToolExecutionError` | folder not found; path is a file; permission denied (`cannot list '<display>' (permission denied)`) | observation via the loop |
| none | empty folder; entry that vanished mid-scan; size `OSError` | normal output (skipped / `size unknown`) |

### Test scenarios (`tests/test_list_files.py`)

Use `sandbox` (root has `archive/`, `notes.txt`, `meeting-2024-03.txt`, `empty.txt`, `logo.bin`; `archive/old-notes.txt`). `make_link` lives in `tests/test_sandbox.py`; reuse or move it, and skip when links cannot be created.

1. Root listing: `[dir] archive` first, then files alphabetically with `(N bytes)`; `empty.txt` shows `(0 bytes)`; header count is correct.
2. Subfolder `archive`: header names `'archive'`, one file line.
3. Empty folder (`drafts` created in the test): exactly `The folder 'drafts' is empty.`
4. Entry cap: `max_entries` smaller than the folder; only that many lines plus header plus `... [N more entries not shown]`; header count is the total.
5. Link pointing outside: shown as `[link] name`, no size, outside secret not listed or read.
6. `path` `"../"`, an absolute path, and a file path: `SandboxError`, `SandboxError`, `ToolExecutionError` ("is a file, not a folder").
7. Missing folder: `ToolExecutionError("folder 'nope' not found")`.
8. Name containing a newline: line stays one line, newline replaced by a space (skip if the OS refuses the name).
9. No absolute host path appears in any output or error text (assert `str(sandbox.root)` not in them).
10. Snapshot before, `assert_unchanged` after: the outside secret and every file are unchanged.
11. Extras worth adding: hidden file (`.hidden`) listed; casefold ordering (`B.txt` vs `a.txt`); size `OSError` gives `size unknown` (monkeypatch); name over 255 chars is cut with `...`; 200 entries under 100 ms is optional.

## Notes

### Design decisions to keep

- **Do not call `display_path` per entry.** It follows links and raises `SandboxError` for a link that leaves the sandbox, which would break the listing. Use the entry's own name; call `display_path` only once, for the listed folder.
- **Link detection (spec 8)**: an entry is a link when `entry.is_symlink()` is true, or when `Path(entry.path).resolve().parent` differs from the resolved listed folder (catches Windows junctions, which `is_symlink()` misses on Python 3.10). If resolving raises `OSError`/`RuntimeError`, treat the entry as a link (safe default; assumption, not in the spec). Use `entry.is_dir(follow_symlinks=False)` and `entry.stat(follow_symlinks=False)` so nothing is followed.
- **Deviation from spec 3.8 (review F3)**: the parent check alone shows a junction to a sibling folder (`alias -> archive`) as `[dir]`. The code also treats an entry as a link when `stat.st_reparse_tag` is a symlink (`0xA000000C`) or junction (`0xA0000003`) tag. The tag is used instead of the generic reparse-point attribute so OneDrive placeholder folders are not flagged. The parent check stays as the spec's fallback.
- **Scale (NFR)**: scan with `os.scandir`, not `iterdir()`. Sorting needs every name, but size stats and line formatting are needed only for the shown entries. Suggested shape: one cheap pass collecting `(group, name.casefold(), entry)`, count the total, pick the first `max_entries` with `heapq.nsmallest` (or a sort), then stat only those. Do the junction/parent check only for entries that look like folders (files cannot be junctions). Ties keep on-disk order, so include the scan index in the sort key.
- **Vanished vs size error**: `FileNotFoundError` while reading an entry means it vanished: skip it and do not count it. Any other `OSError` while reading its size means `[file] name (size unknown)`.
- **Name cleaning**: `clean_text` keeps `\n` and `\t`, and its truncation marker is multi-line, so do not rely on it alone. Replace `\r`, `\n` and `\t` with a space first, then call `clean_text(name, 255)`-style cleaning for control/invisible characters (call it with a large `max_chars`), then cut to 255 characters and append `...` if longer (spec 9). If cleaning leaves an empty name, show a placeholder (assumption, not in the spec).
- **Permission denied**: catch `PermissionError` from `os.scandir` and raise `ToolExecutionError("cannot list '<display>' (permission denied)")`. Any other `OSError` from `scandir`: a generic `ToolExecutionError("cannot list '<display>'")` (assumption: the spec covers only permission denied). Never include `str(OSError)`; it can hold an absolute host path.
- **Why a builder**: `root` and `max_entries` are bound once (closure), so the model cannot pass them; only `path` comes from the model. The returned function takes `dict[str, Any]` to match `ToolFunction`, and reads `args.get("path", ".")`. The registry already enforces the schema (type, `maxLength`, no extra keys) before the call.
- **Open questions from the spec (keep as written)**: one level only (model calls again for subfolders); links are shown as `[link]`, not hidden.

### Boundaries

- Module: `src/assistant/tools/list_files.py` imports only from `assistant.errors`, `assistant.models`, `assistant.tools._sandbox`, `assistant.tools._text`, `assistant.tools.registry` (for `ToolFunction`) and the standard library. No imports from `agent`, `llm` or `cli`.
- Read-only: no `open()`, `write_*`, `rename`, `unlink`. No `print` (library code); `logging` only if useful, and never log absolute paths.
- Output bound: at most `max_entries` lines plus header and footer (about 20 KB at the default of 200). The agent loop still applies `MAX_OBSERVATION_CHARS` separately (spec 15).
- Python 3.10+, ruff line length 100, mypy clean on `src/`, type hints on every signature, `pathlib.Path` where practical, docstrings on public functions.
- Dependencies: specs 02, 03, 05, 07, 08 (all already in the repo). Registration in the registry is spec 12, not this feature.
- Run everything through `.venv` (`.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .`, `-m mypy src`).

### Milestones (from the spec)

1. M1 (2 h): schema, resolution and the listing function.
2. M2 (1 h): cap, empty-folder reply, per-entry error handling.
3. M3 (1.5 h): link handling.
4. M4 (1.5 h): `tests/test_list_files.py`.

## History

- **path-guard** (`feature/path-guard`): Added `src/assistant/tools/_sandbox.py` (`resolve_in_sandbox`, `validate_new_name`, `display_path`), `tests/test_sandbox_guard.py`, and documented the check-then-use race in `README.md`.
- **hostile-path-tests** (`feature/hostile-path-tests`): Added `tests/test_sandbox.py` with `make_link` and full hostile-path, symlink/junction, look-alike, name-trick, `validate_new_name`, `display_path`, error-text, positive, and long-path tests.
- **tool-registry** (`feature/tool-registry`): Added `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` & `types-jsonschema==4.26.0.20261006`, and documented the `jsonschema`-over-`pydantic` decision in `README.md`.
- **text-cleaning** (`feature/text-cleaning`): Added `src/assistant/tools/_text.py` (`TRUNCATION_MARKER_TEMPLATE`, `clean_text`), `src/assistant/logtext.py` (`DEFAULT_LOG_CHARS`, `safe_log_text`), `tests/test_text.py`, and `tests/test_logtext.py`.
