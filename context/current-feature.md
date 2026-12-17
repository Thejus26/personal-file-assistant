# Current Feature

## Status

Not Started

## Goals

<!-- Define measurable criteria and deliverables for the feature -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- **path-guard** (`feature/path-guard`): Added `src/assistant/tools/_sandbox.py` (`resolve_in_sandbox`, `validate_new_name`, `display_path`), `tests/test_sandbox_guard.py`, and documented the check-then-use race in `README.md`.
- **hostile-path-tests** (`feature/hostile-path-tests`): Added `tests/test_sandbox.py` with `make_link` and full hostile-path, symlink/junction, look-alike, name-trick, `validate_new_name`, `display_path`, error-text, positive, and long-path tests.
- **tool-registry** (`feature/tool-registry`): Added `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` & `types-jsonschema==4.26.0.20261006`, and documented the `jsonschema`-over-`pydantic` decision in `README.md`.
