"""Tests for configuration loading and validation in assistant.config."""

import os
import traceback
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from assistant import config
from assistant.config import (
    DEFAULT_LLM_MAX_RETRIES,
    DEFAULT_LLM_TIMEOUT_SECONDS,
    DEFAULT_MAX_FILE_CHARS,
    DEFAULT_MAX_ITERATIONS,
    DEFAULT_MAX_LIST_ENTRIES,
    DEFAULT_MAX_OBSERVATION_CHARS,
    DEFAULT_MAX_READ_BYTES,
    load_settings,
)
from assistant.errors import ConfigError

SENTINEL_KEY = "sk-sentinel-secret-key-999"


def _base_env(sandbox: Path) -> dict[str, str]:
    return {
        "LLM_API_KEY": SENTINEL_KEY,
        "MODEL_NAME": "test-model",
        "SANDBOX_DIR": str(sandbox),
    }


def _fake_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point config at a throwaway project root so no real .env or sandbox/ is touched."""
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setattr(config, "_find_project_root", lambda: project)
    return project


def _clear_settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove any real setting from the process environment for the duration of a test."""
    for key in ("LLM_API_KEY", "MODEL_NAME", "SANDBOX_DIR"):
        monkeypatch.delenv(key, raising=False)


def test_defaults_when_only_required_vars_set(tmp_path: Path) -> None:
    """Only required vars set yields all DEFAULT_* constants."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    settings = load_settings(_base_env(sandbox))

    assert settings.llm_api_key == SENTINEL_KEY
    assert settings.model_name == "test-model"
    assert settings.sandbox_root == sandbox.resolve()
    assert settings.max_iterations == DEFAULT_MAX_ITERATIONS
    assert settings.max_read_bytes == DEFAULT_MAX_READ_BYTES
    assert settings.max_file_chars == DEFAULT_MAX_FILE_CHARS
    assert settings.max_observation_chars == DEFAULT_MAX_OBSERVATION_CHARS
    assert settings.max_list_entries == DEFAULT_MAX_LIST_ENTRIES
    assert settings.llm_timeout_seconds == DEFAULT_LLM_TIMEOUT_SECONDS
    assert settings.llm_max_retries == DEFAULT_LLM_MAX_RETRIES


def test_numeric_overrides_accepted(tmp_path: Path) -> None:
    """Valid numeric overrides replace defaults."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    env.update(
        {
            "MAX_ITERATIONS": "5",
            "MAX_READ_BYTES": "1024",
            "MAX_FILE_CHARS": "100",
            "MAX_OBSERVATION_CHARS": "100",
            "MAX_LIST_ENTRIES": "25",
            "LLM_TIMEOUT_SECONDS": "2.5",
            "LLM_MAX_RETRIES": "0",
        }
    )
    settings = load_settings(env)

    assert settings.max_iterations == 5
    assert settings.max_read_bytes == 1024
    assert settings.max_file_chars == 100
    assert settings.max_observation_chars == 100
    assert settings.max_list_entries == 25
    assert settings.llm_timeout_seconds == 2.5
    assert settings.llm_max_retries == 0


@pytest.mark.parametrize("missing_key", ["LLM_API_KEY", "MODEL_NAME", "SANDBOX_DIR"])
@pytest.mark.parametrize("empty_val", [None, "", "   "])
def test_missing_or_whitespace_required_var_raises(
    tmp_path: Path, missing_key: str, empty_val: str | None
) -> None:
    """Missing or whitespace-only required variables raise ConfigError naming the key."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    if empty_val is None:
        del env[missing_key]
    else:
        env[missing_key] = empty_val

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    msg = str(exc_info.value)
    assert missing_key in msg
    assert SENTINEL_KEY not in msg


@pytest.mark.parametrize(
    "var_name",
    [
        "MAX_ITERATIONS",
        "MAX_READ_BYTES",
        "MAX_FILE_CHARS",
        "MAX_OBSERVATION_CHARS",
        "MAX_LIST_ENTRIES",
    ],
)
@pytest.mark.parametrize("bad_val", ["0", "-1", "abc", "1.5"])
def test_bad_positive_int_overrides_raise(tmp_path: Path, var_name: str, bad_val: str) -> None:
    """Non-positive or non-integer values for int fields raise ConfigError naming the key."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    env[var_name] = bad_val

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert var_name in str(exc_info.value)
    assert SENTINEL_KEY not in str(exc_info.value)


@pytest.mark.parametrize("bad_val", ["-1", "abc", "1.5"])
def test_bad_retries_raises(tmp_path: Path, bad_val: str) -> None:
    """LLM_MAX_RETRIES rejects negative or non-integer values."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    env["LLM_MAX_RETRIES"] = bad_val

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert "LLM_MAX_RETRIES" in str(exc_info.value)


@pytest.mark.parametrize("bad_val", ["0", "-2.5", "abc", "nan", "inf"])
def test_bad_timeout_raises(tmp_path: Path, bad_val: str) -> None:
    """LLM_TIMEOUT_SECONDS rejects non-positive, non-finite, or non-numeric values."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    env["LLM_TIMEOUT_SECONDS"] = bad_val

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert "LLM_TIMEOUT_SECONDS" in str(exc_info.value)


def test_file_chars_greater_than_observation_chars_raises(tmp_path: Path) -> None:
    """MAX_FILE_CHARS > MAX_OBSERVATION_CHARS raises ConfigError."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env = _base_env(sandbox)
    env["MAX_FILE_CHARS"] = "9000"

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert "MAX_FILE_CHARS" in str(exc_info.value)


def test_filesystem_root_refused(tmp_path: Path) -> None:
    """A filesystem root is refused with 'filesystem root' wording."""
    root = Path(tmp_path.anchor)
    env = _base_env(root)

    with pytest.raises(ConfigError) as exc_info:
        load_settings(env)

    assert "filesystem root" in str(exc_info.value).lower()


def test_home_directory_refused_but_subfolder_allowed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The user's home directory is refused, while a subfolder of home is allowed."""
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    with pytest.raises(ConfigError):
        load_settings(_base_env(fake_home))

    sub = fake_home / "workspace"
    sub.mkdir()
    settings = load_settings(_base_env(sub))
    assert settings.sandbox_root == sub.resolve()


def test_sandbox_missing_or_file_raises(tmp_path: Path) -> None:
    """A missing path or a regular file raises ConfigError."""
    missing = tmp_path / "does_not_exist"
    with pytest.raises(ConfigError):
        load_settings(_base_env(missing))

    file_path = tmp_path / "a_file.txt"
    file_path.write_text("hi", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(_base_env(file_path))


def test_trailing_separator_and_mixed_slashes_normalised(tmp_path: Path) -> None:
    """Trailing separators and mixed slashes normalise to the same resolved Path."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    env_a = _base_env(sandbox)
    env_b = {**_base_env(sandbox), "SANDBOX_DIR": f"{sandbox}/" + os.sep}

    assert load_settings(env_a).sandbox_root == load_settings(env_b).sandbox_root


def test_relative_sandbox_resolves_against_project_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Relative SANDBOX_DIR resolves against the project root, not cwd.

    Uses a throwaway project root, so the test does not need the real (gitignored) sandbox/.
    """
    project = _fake_project(tmp_path, monkeypatch)
    (project / "sandbox").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "sandbox").mkdir()  # a decoy: must NOT be chosen
    monkeypatch.chdir(elsewhere)

    settings = load_settings({**_base_env(project), "SANDBOX_DIR": "sandbox"})

    assert settings.sandbox_root == (project / "sandbox").resolve()


def test_symlink_to_filesystem_root_refused(tmp_path: Path) -> None:
    """A symlink pointing to a filesystem root is refused."""
    link = tmp_path / "root_link"
    root = Path(tmp_path.anchor)
    try:
        link.symlink_to(root, target_is_directory=True)
    except OSError:
        pytest.skip("OS does not permit creating directory symlinks without elevation.")

    with pytest.raises(ConfigError) as exc_info:
        load_settings(_base_env(link))

    assert "filesystem root" in str(exc_info.value).lower()


def test_api_key_hidden_from_repr(tmp_path: Path) -> None:
    """repr(settings) never exposes llm_api_key."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    settings = load_settings(_base_env(sandbox))
    assert SENTINEL_KEY not in repr(settings)


def _write_dotenv(project: Path, sandbox: Path, model: str = "dotenv-model") -> Path:
    dotenv_file = project / ".env"
    dotenv_file.write_text(
        f"LLM_API_KEY={SENTINEL_KEY}\nMODEL_NAME={model}\nSANDBOX_DIR={sandbox}\n",
        encoding="utf-8",
    )
    return dotenv_file


def test_env_none_reads_project_dotenv_without_touching_os_environ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """load_settings(None) reads the project .env from any cwd and leaves os.environ alone."""
    project = _fake_project(tmp_path, monkeypatch)
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    dotenv_file = _write_dotenv(project, sandbox)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)  # the .env must be found by project root, not by cwd
    _clear_settings_env(monkeypatch)
    before = dict(os.environ)

    settings = load_settings(None)

    assert settings.model_name == "dotenv-model"
    assert settings.sandbox_root == sandbox.resolve()
    assert dict(os.environ) == before  # D1: nothing from .env leaked into the process

    # D1: a second call must re-read the file, not a cache left behind in os.environ.
    dotenv_file.unlink()
    with pytest.raises(ConfigError, match="LLM_API_KEY"):
        load_settings(None)


def test_env_none_process_environment_wins_over_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real environment variable overrides the same key in .env."""
    project = _fake_project(tmp_path, monkeypatch)
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    _write_dotenv(project, sandbox)
    _clear_settings_env(monkeypatch)
    monkeypatch.setenv("MODEL_NAME", "process-model")

    assert load_settings(None).model_name == "process-model"


def test_env_none_works_without_dotenv_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An absent .env is not an error when the variables are in the process environment."""
    _fake_project(tmp_path, monkeypatch)
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    for key, value in _base_env(sandbox).items():
        monkeypatch.setenv(key, value)

    assert load_settings(None).sandbox_root == sandbox.resolve()


def test_explicit_mapping_ignores_dotenv_and_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With an explicit mapping, neither .env nor os.environ is consulted."""
    project = _fake_project(tmp_path, monkeypatch)
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    _write_dotenv(project, sandbox)
    for key, value in _base_env(sandbox).items():
        monkeypatch.setenv(key, value)

    with pytest.raises(ConfigError, match="LLM_API_KEY"):
        load_settings({})


@pytest.mark.parametrize(
    ("variable", "bad_value"),
    [("MAX_ITERATIONS", "zzz9"), ("LLM_TIMEOUT_SECONDS", "zzz9")],
)
def test_traceback_does_not_contain_bad_value(
    tmp_path: Path, variable: str, bad_value: str
) -> None:
    """D2: the chained cause must not carry the raw value into a traceback."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    with pytest.raises(ConfigError) as exc_info:
        load_settings({**_base_env(sandbox), variable: bad_value})

    rendered = "".join(traceback.format_exception(exc_info.value))
    assert variable in rendered
    assert bad_value not in rendered
    assert SENTINEL_KEY not in rendered


def test_traceback_does_not_contain_missing_sandbox_path(tmp_path: Path) -> None:
    """D2: a missing sandbox path must not appear in the traceback text."""
    missing = tmp_path / "distinctive-missing-folder-zzz9"
    with pytest.raises(ConfigError) as exc_info:
        load_settings(_base_env(missing))

    rendered = "".join(traceback.format_exception(exc_info.value))
    assert "distinctive-missing-folder-zzz9" not in rendered


def test_nul_character_in_sandbox_dir_is_a_config_error(tmp_path: Path) -> None:
    """D3: an unresolvable path raises ConfigError, never ValueError or RuntimeError."""
    with pytest.raises(ConfigError, match="SANDBOX_DIR"):
        load_settings({**_base_env(tmp_path), "SANDBOX_DIR": "a\x00b"})


def test_unknown_home_directory_does_not_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D3: if the home folder cannot be determined, the home check is skipped, not crashed."""

    def no_home() -> Path:
        raise RuntimeError("no home")

    monkeypatch.setattr(Path, "home", staticmethod(no_home))
    sandbox = tmp_path / "box"
    sandbox.mkdir()

    assert load_settings(_base_env(sandbox)).sandbox_root == sandbox.resolve()


def test_settings_is_frozen(tmp_path: Path) -> None:
    """Settings is immutable; attribute assignment raises FrozenInstanceError."""
    sandbox = tmp_path / "box"
    sandbox.mkdir()
    settings = load_settings(_base_env(sandbox))

    with pytest.raises(FrozenInstanceError):
        settings.max_iterations = 99  # type: ignore[misc]
