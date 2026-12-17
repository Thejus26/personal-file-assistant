# Current Feature

## Status

Not Started

## Goals

<!-- Measurable criteria and deliverables for the feature -->

## Notes

<!-- Design constraints, module boundaries, API behavior, or tool-schema requirements -->

## History

- **sandbox-enforcement-decision** (2026-12-17): Documented sandbox enforcement decision (Option A: path checks only) in `docs/sandbox-decision.md` and resolved the open question in `context/project-overview.md` and `context/project-structure.md`.
- **shared-types-and-test-harness** (2026-12-17): Added frozen shared dataclasses (`src/assistant/models.py`), `FakeLLM` and `assert_history_valid` (`tests/fakes.py`), `Sandbox` fixture (`tests/conftest.py`), and offline unit tests (`tests/test_models.py`, `tests/test_fakes.py`, `tests/test_sandbox_fixture.py`).
- **errors-and-configuration** (2026-12-17): Added typed `AssistantError` hierarchy (`src/assistant/errors.py`), frozen `Settings` and `load_settings` with `.env` loading and sandbox root validation (`src/assistant/config.py`), and offline unit tests (`tests/test_errors.py`, `tests/test_config.py`).
- **environment-and-tooling** (2026-12-17): Set up `.venv`, pinned `requirements.txt` and `requirements-dev.txt`, `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, `.gitignore`, local `sandbox/` samples, and `README.md` setup instructions.
