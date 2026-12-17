# 02. Errors and Configuration

- **Roadmap source**: `spec-roadmap.md`, Sprint 1 > Task 1.2 (subtasks 1.2.1 to 1.2.5)
- **Branch**: `feature/errors-and-configuration`
- **Estimate**: 7.5 h
- **Status**: Not started

## 1. Overview

Define the exception hierarchy used everywhere, and load all settings and limits from the environment with validation. Both are foundations: the tools raise these errors, the agent decides which to catch, and every size cap comes from here instead of from inline numbers.

Business value: failures are explicit and typed, secrets never leak through error text, and an unsafe sandbox folder is refused before the agent can touch it.

Relation to the roadmap: second task of Sprint 1. Specs 05 to 21 import from `errors.py` and `config.py`.

## 2. Goals and Non-Goals

**Goals**
- A small typed exception tree rooted at `AssistantError`.
- `Settings` loaded from the environment and `.env`, with defaults and overrides.
- Startup validation of the sandbox root.

**Non-goals**
- The sandbox path checks for individual tool calls (spec 05).
- Choosing the LLM provider (spec 13).
- Reading or writing the user's files.

## 3. Functional Requirements

1. `errors.py` imports nothing from the package and defines: `AssistantError(Exception)`; `ToolError(AssistantError)` with subclasses `UnknownToolError`, `InvalidArgumentsError`, `ToolExecutionError` and `SandboxError`; `LLMError(AssistantError)` with subclasses `APIError`, `RateLimitError`, `LLMTimeoutError`; `MaxIterationsError(AssistantError)`; `ConfigError(AssistantError)`. The `ToolError` and `LLMError` subclasses come from `context/coding-standards.md` section 5 (the structure file lists only the base classes).
2. Every class has a one-line docstring.
3. `MaxIterationsError` accepts `iterations: int` and exposes it as an attribute.
4. `raise X(...) from exc` preserves `__cause__` for every class.
5. `config.py` defines these defaults as module constants: `DEFAULT_MAX_ITERATIONS = 10`, `DEFAULT_MAX_READ_BYTES = 200_000`, `DEFAULT_MAX_FILE_CHARS = 6_000`, `DEFAULT_MAX_OBSERVATION_CHARS = 8_000`, `DEFAULT_MAX_LIST_ENTRIES = 200`, `DEFAULT_LLM_TIMEOUT_SECONDS = 30.0`, `DEFAULT_LLM_MAX_RETRIES = 2`. These values are assumptions (see section 10).
6. `Settings` is a frozen dataclass with fields `llm_api_key: str` (excluded from `repr`), `model_name: str`, `sandbox_root: Path`, `max_iterations`, `max_read_bytes`, `max_file_chars`, `max_observation_chars`, `max_list_entries`, `llm_timeout_seconds`, `llm_max_retries`.
7. `load_settings(env: Mapping[str, str] | None = None) -> Settings` reads `.env` with `python-dotenv` when `env` is `None`, otherwise only the given mapping (so tests never read a real `.env`).
8. Environment variables: `LLM_API_KEY` (required), `MODEL_NAME` (required), `SANDBOX_DIR` (required), and optional overrides `MAX_ITERATIONS`, `MAX_READ_BYTES`, `MAX_FILE_CHARS`, `MAX_OBSERVATION_CHARS`, `MAX_LIST_ENTRIES`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`.
9. A missing required variable raises `ConfigError` naming the variable but never printing any value.
10. A numeric override that is not a positive number (`0`, negative, text) raises `ConfigError` naming the variable only. `LLM_MAX_RETRIES` may be `0`.
11. `MAX_FILE_CHARS` must be less than or equal to `MAX_OBSERVATION_CHARS`, otherwise `ConfigError`.
12. A relative `SANDBOX_DIR` is resolved against the project root (the folder holding `pyproject.toml`, found from the location of `config.py`).
13. The sandbox root must exist and be a directory, and is stored resolved (absolute, symlinks followed).
14. The sandbox root is refused (`ConfigError`) if it is a filesystem root (its parent equals itself) or equals the user's home folder.
15. No limit appears as an inline number elsewhere in `src/`.

## 4. Non-Functional Requirements

- **Security**: no `ConfigError` message, `repr(Settings)` or log line contains the API key or any variable value.
- **Determinism**: `load_settings` with an explicit mapping depends on no ambient state except the filesystem checks in requirement 13 and 14.
- **Performance**: `load_settings` completes in under 50 ms.
- **Typing**: `mypy --strict` passes; no `Any` in the public signatures.

## 5. User Stories

**US-1: Missing key**
- Given an environment without `LLM_API_KEY`
- When `load_settings` runs
- Then it raises `ConfigError` whose message names `LLM_API_KEY` and contains no other variable's value.

**US-2: Unsafe sandbox**
- Given `SANDBOX_DIR=C:\`
- When `load_settings` runs
- Then it raises `ConfigError` stating the folder is a filesystem root.

**US-3: Override a limit**
- Given `MAX_ITERATIONS=5` in the environment
- When `load_settings` runs
- Then `settings.max_iterations == 5`.

**US-4: Bad limit**
- Given `MAX_FILE_CHARS=abc`
- When `load_settings` runs
- Then it raises `ConfigError` naming `MAX_FILE_CHARS`.

## 6. Dependencies

- Spec 01 (environment).
- Libraries: `python-dotenv`, standard library (`dataclasses`, `pathlib`, `os`).

## 7. Data Model and Key Entities

```
AssistantError
├── ToolError
│   ├── UnknownToolError
│   ├── InvalidArgumentsError
│   ├── ToolExecutionError
│   └── SandboxError
├── LLMError
│   ├── APIError
│   ├── RateLimitError
│   └── LLMTimeoutError
├── MaxIterationsError(iterations)
└── ConfigError
```

`Settings` (frozen dataclass): fields listed in requirement 6.

## 8. Interface Contracts

```python
def load_settings(env: Mapping[str, str] | None = None) -> Settings: ...
```

Raises `ConfigError` only. Reads the filesystem only to resolve and check the sandbox root.

## 9. Edge Cases and Error Handling

- Whitespace-only values for required variables count as missing.
- `SANDBOX_DIR` pointing at a file, a missing path, or a path that is a symlink to a filesystem root: `ConfigError` (the resolved path is checked).
- `SANDBOX_DIR` with a trailing separator or mixed slashes: accepted and normalised.
- `.env` absent: not an error if the variables are in the process environment.
- Very large numeric overrides: accepted (no upper bound), since no source states one.
- Case differences of Windows paths do not defeat the home-folder check (compare resolved paths with `os.path.normcase`).

## 10. Open Questions and Assumptions

- **Assumption**: the default values in requirement 5 are starting points; the overview leaves the caps open (overview open question 4). They are tuned in spec 22.
- **Assumption**: `MAX_READ_BYTES` is a new setting not named in the structure file (marked inferred in the roadmap).
- **Open**: whether refusing the home folder is too strict for a user who deliberately wants a subfolder of it (a subfolder is allowed; only the home folder itself is refused).

## 11. Milestones

1. **M1** (1 h): `errors.py` and `tests/test_errors.py`.
2. **M2** (1.5 h): constants and `Settings` in `config.py`.
3. **M3** (2 h): `load_settings` with validation.
4. **M4** (1.5 h): sandbox root validation.
5. **M5** (1.5 h): `tests/test_config.py` (defaults, overrides, missing, invalid, unsafe roots).
