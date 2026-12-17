# Current Feature

## Status

Not Started

## Goals

<!-- Run /feature load to load a feature spec -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- `rename-file-tool` (2026-12-17): Added `build_rename_file_tool` and `ConfirmRename` in `src/assistant/tools/rename_file.py`, offline tests in `tests/test_rename_file.py`, recorded confirmation decision in `context/project-overview.md` and `context/project-structure.md`, and documented clash race in `README.md` (spec 11).
- `read-file-tool` (2026-12-17): Added `build_read_file_tool` in `src/assistant/tools/read_file.py`, offline tests in `tests/test_read_file.py`, and recorded file-type decision in `context/project-overview.md` (spec 10).
- `list-files-tool` (2026-12-17): Added `build_list_files_tool` in `src/assistant/tools/list_files.py` and offline tests in `tests/test_list_files.py` (spec 09).
