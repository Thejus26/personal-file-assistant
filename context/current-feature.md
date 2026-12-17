# Current Feature: errors-and-configuration

## Status

In Progress

## Goals

Source spec: `context/specs/02-errors-and-configuration.md` (Sprint 1, Task 1.2). Branch: `feature/errors-and-configuration`. Estimate: 7.5 h.

### Deliverables

| # | File | Purpose |
|---|---|---|
| 1 | `src/assistant/errors.py` | Typed exception tree rooted at `AssistantError`. Imports nothing from the package. |
| 2 | `src/assistant/config.py` | Default constants, frozen `Settings`, `load_settings`, sandbox root validation. |
| 3 | `tests/test_errors.py` | Hierarchy, docstrings, `MaxIterationsError.iterations`, `__cause__` preservation. |
| 4 | `tests/test_config.py` | Defaults, overrides, missing, invalid, unsafe roots, secrecy of messages and repr. |

No new dependencies: `python-dotenv==1.2.4` is already pinned in `requirements.txt`.

### Key signatures

```python
# errors.py
class AssistantError(Exception): ...
class ToolError(AssistantError): ...
class UnknownToolError(ToolError): ...
class InvalidArgumentsError(ToolError): ...
class ToolExecutionError(ToolError): ...
class SandboxError(ToolError): ...
class LLMError(AssistantError): ...
class APIError(LLMError): ...
class RateLimitError(LLMError): ...
class LLMTimeoutError(LLMError): ...
class MaxIterationsError(AssistantError):
    iterations: int
    def __init__(self, iterations: int) -> None: ...
class ConfigError(AssistantError): ...

# config.py
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_MAX_READ_BYTES = 200_000
DEFAULT_MAX_FILE_CHARS = 6_000
DEFAULT_MAX_OBSERVATION_CHARS = 8_000
DEFAULT_MAX_LIST_ENTRIES = 200
DEFAULT_LLM_TIMEOUT_SECONDS = 30.0
DEFAULT_LLM_MAX_RETRIES = 2

@dataclass(frozen=True)
class Settings:
    llm_api_key: str = field(repr=False)
    model_name: str
    sandbox_root: Path
    max_iterations: int
    max_read_bytes: int
    max_file_chars: int
    max_observation_chars: int
    max_list_entries: int
    llm_timeout_seconds: float
    llm_max_retries: int

def load_settings(env: Mapping[str, str] | None = None) -> Settings: ...
```

### Environment variables

- Required: `LLM_API_KEY`, `MODEL_NAME`, `SANDBOX_DIR`. A missing or whitespace-only value is a `ConfigError`.
- Optional overrides: `MAX_ITERATIONS`, `MAX_READ_BYTES`, `MAX_FILE_CHARS`, `MAX_OBSERVATION_CHARS`, `MAX_LIST_ENTRIES`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`.
- `env=None`: read `.env` with `python-dotenv` plus the process environment. `env` given: read only that mapping (tests never touch a real `.env`).

### Validation rules (all raise `ConfigError`)

1. Missing required variable: message names the variable, never a value.
2. Numeric override not a positive number (`0`, negative, text): names the variable only. `LLM_MAX_RETRIES=0` is allowed. No upper bound.
3. `MAX_FILE_CHARS <= MAX_OBSERVATION_CHARS`, otherwise error (check the final values, defaults included).
4. Relative `SANDBOX_DIR` resolves against the project root (folder holding `pyproject.toml`, found by walking up from `config.py`).
5. Sandbox root must exist and be a directory. Store it resolved (absolute, symlinks followed). Trailing separators and mixed slashes are normalised.
6. Refuse a filesystem root (`resolved.parent == resolved`) and the user's home folder (compare with `os.path.normcase`). A subfolder of home is allowed. Check the resolved path, so a symlink to a root is refused.
7. No limit appears as an inline number elsewhere in `src/`.

### Errors

| Error | Raised by | Surfaced to |
|---|---|---|
| `ConfigError` | `load_settings` only | The user at startup (CLI prints it, exits non-zero). Never reaches the model. |
| `ToolError` family, `LLMError` family, `MaxIterationsError` | Defined here, raised in later specs | Tool errors go to the model as observations. `LLMError` and `MaxIterationsError` go to the user. |

### Test scenarios (offline, no LLM, use `tmp_path` and an explicit `env` mapping)

`tests/test_errors.py`
- Every class subclasses `AssistantError` and sits at the documented place in the tree.
- Every class has a non-empty docstring.
- `MaxIterationsError(5).iterations == 5`.
- `raise X(...) from exc` keeps `__cause__` (parametrised over all classes).

`tests/test_config.py`
- Defaults: only the three required vars set, every limit equals its `DEFAULT_*` constant.
- US-3: `MAX_ITERATIONS=5` gives `max_iterations == 5`.
- US-4: `MAX_FILE_CHARS=abc` raises `ConfigError` naming `MAX_FILE_CHARS`.
- US-1: missing `LLM_API_KEY` names it and leaks no other value. Same for `MODEL_NAME` and `SANDBOX_DIR`. Whitespace-only counts as missing.
- Bad numerics: `0`, `-1`, `abc`, `1.5` for int fields. `LLM_MAX_RETRIES=0` accepted. `LLM_TIMEOUT_SECONDS=2.5` accepted.
- `MAX_FILE_CHARS > MAX_OBSERVATION_CHARS` raises. Equal is accepted.
- US-2: filesystem root raises with "filesystem root" wording.
- Home folder refused. Subfolder of home accepted (monkeypatch `Path.home`).
- Sandbox is a file, or missing: `ConfigError`.
- Trailing separator and mixed slashes normalise to the same resolved path.
- Relative `SANDBOX_DIR` resolves against the project root, not the current directory (use `monkeypatch.chdir`).
- Symlink to a filesystem root refused (skip if the OS cannot create symlinks).
- Secrecy: a sentinel API key never appears in `repr(settings)` or in any `ConfigError` message, including those raised for other bad values.
- `env=None` path: monkeypatch `dotenv` loading or `chdir` to a temp folder with a `.env`, confirm it is read. No real `.env` is touched.
- Settings is frozen: assignment raises `FrozenInstanceError`.

### Definition of done

- `.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .` and `-m mypy src` all pass.
- `mypy --strict` clean, no `Any` in public signatures.
- `load_settings` runs under 50 ms.
- Milestones: M1 errors, M2 constants and `Settings`, M3 `load_settings`, M4 sandbox validation, M5 tests.

## Notes

### Boundaries and import direction

- `errors.py` imports nothing from `assistant`. `config.py` imports only `errors` (for `ConfigError`).
- Later specs (05 to 21) import from both. Nothing here imports tools, the agent or the LLM client.
- This feature checks the sandbox root only at startup. Per-call path checks (reject `..`, absolute paths, escaping symlinks) belong to spec 05.
- No `print` in library code. If `config.py` logs, use `logging.getLogger(__name__)` and never log a value.
- Do not choose the LLM provider here (spec 13). `llm_api_key` and `model_name` are plain strings.

### Design reasons (for the learning log)

- **Typed errors**: the agent loop catches `ToolError` and turns it into an observation for the model, but lets `LLMError`, `MaxIterationsError` and `ConfigError` reach the user. One tree makes that a single `except` clause.
- **`ConfigError` never carries values**: a pasted error message or log line must not leak a key or a path from the environment.
- **Home folder refused**: a sandbox equal to home would expose every personal file, which defeats the point of the project. A subfolder stays allowed (open question in spec section 10).
- **Resolved sandbox root**: `Path.resolve()` follows symlinks once at startup, so later containment checks compare against a real path.
- **Frozen `Settings`**: limits cannot be changed mid-run by accident.

### Stale docs to watch

`context/coding-standards.md` section 5 is the source of the `ToolError` and `LLMError` subclass names. `.claude/rules/python-standards.md` still describes project 02 (`MAX_ITERATIONS`, URL guards), so the spec wins where they differ.

### Assumptions

- Default caps are starting values, tuned in spec 22.
- `MAX_READ_BYTES` is inferred, not in the structure file.
- Python's `bool` is not accepted as a number, and `1.5` for an int field is rejected (decision for the implementer, covered by tests).

## History

- **environment-and-tooling** (2026-12-17): Set up `.venv`, pinned `requirements.txt` and `requirements-dev.txt`, `pyproject.toml`, `src/assistant/__init__.py`, `tests/test_package.py`, `.env.example`, `.gitignore`, local `sandbox/` samples, and `README.md` setup instructions.
