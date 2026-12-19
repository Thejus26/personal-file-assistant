"""Offline tests for the command-line entry point."""

from __future__ import annotations

import io
import logging
import re
import runpy
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest

from assistant.cli import (
    EXIT_CONFIG,
    EXIT_INTERRUPTED,
    EXIT_LLM_ERROR,
    EXIT_MAX_STEPS,
    EXIT_OK,
    EXIT_USAGE,
    _make_confirm_rename,
    main,
)
from assistant.config import Settings
from assistant.errors import (
    APIError,
    ConfigError,
    LLMError,
    LLMTimeoutError,
    RateLimitError,
)
from assistant.llm import LLMClient, build_llm_client
from tests.conftest import Sandbox
from tests.fakes import FakeLLM, final, tool_call

_FAKE_API_KEY = "sk-test-sentinel-key-987654"
_ENV_KEYS = (
    "LLM_API_KEY",
    "MODEL_NAME",
    "SANDBOX_DIR",
    "MAX_ITERATIONS",
    "MAX_READ_BYTES",
    "MAX_FILE_CHARS",
    "MAX_OBSERVATION_CHARS",
    "MAX_LIST_ENTRIES",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_RETRIES",
)


@pytest.fixture(autouse=True)
def _isolate_env_and_logging(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep tests free of any real .env file, process env, and leaked root logging state."""
    root_logger = logging.getLogger()
    saved_level = root_logger.level
    saved_handlers = list(root_logger.handlers)

    monkeypatch.setattr("assistant.config.dotenv_values", lambda *args, **kwargs: {})
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)

    yield

    root_logger.setLevel(saved_level)
    root_logger.handlers[:] = saved_handlers


def _set_valid_env(
    monkeypatch: pytest.MonkeyPatch,
    sandbox_root: Path,
    *,
    max_iterations: int | None = None,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", _FAKE_API_KEY)
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setenv("SANDBOX_DIR", str(sandbox_root))
    if max_iterations is not None:
        monkeypatch.setenv("MAX_ITERATIONS", str(max_iterations))


def _factory(fake: FakeLLM) -> Callable[[Settings], LLMClient]:
    def build(_settings: Settings) -> LLMClient:
        return fake

    return build


def _scripted_input(responses: list[str | BaseException]) -> Callable[[str], str]:
    items = iter(responses)

    def read_line(_prompt: str) -> str:
        item = next(items)
        if isinstance(item, BaseException):
            raise item
        return item

    return read_line


def test_single_request_success(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Single request prints the final answer to stdout, empty stderr, exit 0."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([final("hi")])

    code = main(["say hi"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "hi\n"
    assert captured.err == ""
    assert len(fake.calls) == 1
    assert _FAKE_API_KEY not in captured.out
    assert _FAKE_API_KEY not in captured.err


def test_single_request_long_and_unicode_answer(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Long and Unicode answers are printed in full."""
    _set_valid_env(monkeypatch, sandbox.root)
    answer = "caf\u00e9 " * 500 + "\u2603"
    fake = FakeLLM([final(answer)])

    code = main(["long"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == f"{answer}\n"
    assert captured.err == ""


def test_unencodable_characters_are_replaced_not_fatal(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
) -> None:
    """A console that cannot encode a character gets '?' instead of a crash (spec 19, section 9).

    capsys streams are UTF-8 and can never raise UnicodeEncodeError, so this test swaps in strict
    cp1252 streams. It fails if the CLI stops switching its streams to errors="replace".
    """
    _set_valid_env(monkeypatch, sandbox.root)
    out_bytes = io.BytesIO()
    err_bytes = io.BytesIO()
    # newline="\n" keeps the byte comparison identical on Windows (no "\r\n" translation).
    out = io.TextIOWrapper(
        out_bytes, encoding="cp1252", errors="strict", newline="\n", write_through=True
    )
    err = io.TextIOWrapper(
        err_bytes, encoding="cp1252", errors="strict", newline="\n", write_through=True
    )
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    fake = FakeLLM([final("snow \u2603 man")])

    code = main(["snow"], client_factory=_factory(fake))

    assert code == EXIT_OK
    assert out_bytes.getvalue() == b"snow ? man\n"
    assert err_bytes.getvalue() == b""


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (LLMTimeoutError("internal detail"), "Error: the model API timed out"),
        (RateLimitError("retry-after=99"), "Error: the model API rate limit was reached"),
        (APIError(f"Bearer {_FAKE_API_KEY}"), "Error: could not reach the model API"),
        (LLMError(f"secret {_FAKE_API_KEY}"), "Error: could not reach the model API"),
    ],
)
def test_single_request_llm_errors(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
    error: LLMError,
    expected_message: str,
) -> None:
    """Every LLMError maps to exit 1 and fixed wording with no secret or traceback."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([error])

    code = main(["hello"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_LLM_ERROR
    assert captured.out == ""
    assert captured.err.splitlines()[-1] == expected_message
    assert "Traceback" not in captured.err
    assert _FAKE_API_KEY not in captured.err


def test_single_request_max_iterations(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Hitting max iterations in single mode exits with 4 and one clear line."""
    _set_valid_env(monkeypatch, sandbox.root, max_iterations=2)
    fake = FakeLLM([tool_call("list_files", {}), tool_call("list_files", {})])

    code = main(["loop"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_MAX_STEPS
    assert captured.out == ""
    assert (
        captured.err.splitlines()[-1] == "Error: the assistant used all 2 steps without finishing"
    )
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("argv", [["--unknown"], [""], ["   "], ["\t\n"]])
def test_usage_errors_return_exit_2(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """Unknown options and empty/whitespace-only single requests return exit 2."""
    code = main(argv)

    captured = capsys.readouterr()
    assert code == EXIT_USAGE
    assert captured.out == ""
    assert captured.err != ""
    assert "Traceback" not in captured.err


def test_help_returns_exit_0(capsys: pytest.CaptureFixture[str]) -> None:
    """--help prints usage text and returns 0 without raising SystemExit."""
    code = main(["--help"])

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "assistant" in captured.out
    assert captured.err == ""


def test_missing_api_key_returns_exit_3(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing LLM_API_KEY exits with 3 and names only the variable."""
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setenv("SANDBOX_DIR", str(sandbox.root))

    code = main(["hi"])

    captured = capsys.readouterr()
    assert code == EXIT_CONFIG
    assert captured.out == ""
    assert captured.err == "Error: Missing or empty required environment variable: LLM_API_KEY\n"
    assert "Traceback" not in captured.err


def test_bad_sandbox_dir_returns_exit_3(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing SANDBOX_DIR exits with 3 and prints one error line without traceback."""
    missing = tmp_path / "does-not-exist"
    monkeypatch.setenv("LLM_API_KEY", _FAKE_API_KEY)
    monkeypatch.setenv("MODEL_NAME", "test-model")
    monkeypatch.setenv("SANDBOX_DIR", str(missing))

    code = main(["hi"])

    captured = capsys.readouterr()
    assert code == EXIT_CONFIG
    assert captured.out == ""
    assert captured.err == "Error: SANDBOX_DIR does not exist or cannot be resolved.\n"
    assert str(missing) not in captured.err
    assert "Traceback" not in captured.err
    assert _FAKE_API_KEY not in captured.err


def test_client_factory_config_error_returns_exit_3(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """ConfigError raised by client_factory is mapped to exit 3."""
    _set_valid_env(monkeypatch, sandbox.root)

    def failing_factory(_settings: Settings) -> LLMClient:
        raise ConfigError("client configuration invalid")

    code = main(["hi"], client_factory=failing_factory)

    captured = capsys.readouterr()
    assert code == EXIT_CONFIG
    assert captured.err == "Error: client configuration invalid\n"
    assert "Traceback" not in captured.err


@pytest.mark.parametrize(
    ("flags", "expected_level"),
    [
        ([], logging.WARNING),
        (["-v"], logging.INFO),
        (["-vv"], logging.DEBUG),
        (["-vvv"], logging.DEBUG),
    ],
)
def test_verbosity_sets_root_logger_level(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    expected_level: int,
) -> None:
    """None -> WARNING, -v -> INFO, -vv (and more) -> DEBUG; no secret logged."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([final("ok")])

    code = main([*flags, "ping"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert logging.getLogger().level == expected_level
    assert _FAKE_API_KEY not in captured.out
    assert _FAKE_API_KEY not in captured.err


def test_logs_go_to_stderr_in_the_documented_format(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """-v writes '%(levelname)s %(name)s: %(message)s' lines to stderr and nothing to stdout."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([final("ok")])

    code = main(["-v", "ping"], client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "ok\n"
    log_lines = captured.err.splitlines()
    assert log_lines, "expected at least one INFO log line on stderr at -v"
    assert re.search(r"^INFO assistant\.agent: step=1 ", captured.err, re.MULTILINE)
    for line in log_lines:
        assert re.match(r"^[A-Z]+ [\w.]+: ", line), line


def test_vv_with_real_client_never_logs_the_api_key(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """At -vv the real GroqLLMClient (mock transport) must not put the key in any output."""
    _set_valid_env(monkeypatch, sandbox.root)
    seen_auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(request.headers.get("authorization", ""))
        return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})

    def real_client(settings: Settings) -> LLMClient:
        http_client = httpx.Client(transport=httpx.MockTransport(handler))
        return build_llm_client(settings, http_client=http_client)

    code = main(["-vv", "ping"], client_factory=real_client)

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "pong\n"
    # The real client sent the key, so the absence checks below are meaningful.
    assert seen_auth_headers == [f"Bearer {_FAKE_API_KEY}"]
    assert _FAKE_API_KEY not in captured.out
    assert _FAKE_API_KEY not in captured.err


def test_client_factory_not_called_when_settings_fail(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Startup order: a ConfigError from load_settings stops before the client is built."""
    calls: list[Settings] = []

    def recording_factory(settings: Settings) -> LLMClient:
        calls.append(settings)
        return FakeLLM([final("unused")])

    code = main(["hi"], client_factory=recording_factory)

    assert code == EXIT_CONFIG
    assert calls == []
    assert "LLM_API_KEY" in capsys.readouterr().err


def test_settings_not_loaded_after_usage_error(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
) -> None:
    """Startup order: argparse runs first, so a usage error never loads settings or the client."""
    _set_valid_env(monkeypatch, sandbox.root)
    loaded: list[bool] = []
    built: list[bool] = []
    monkeypatch.setattr("assistant.cli.load_settings", lambda *a, **k: loaded.append(True))

    def recording_factory(_settings: Settings) -> LLMClient:
        built.append(True)
        return FakeLLM([])

    code = main(["--bogus"], client_factory=recording_factory)

    assert code == EXIT_USAGE
    assert loaded == []
    assert built == []


def test_max_observation_chars_reaches_the_agent(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
) -> None:
    """MAX_OBSERVATION_CHARS from the environment bounds what the model sees from a tool."""
    _set_valid_env(monkeypatch, sandbox.root)
    monkeypatch.setenv("MAX_OBSERVATION_CHARS", "60")
    monkeypatch.setenv("MAX_FILE_CHARS", "50")
    for index in range(30):
        (sandbox.root / f"document-number-{index:02d}.txt").write_text("x", encoding="utf-8")
    fake = FakeLLM([tool_call("list_files", {}), final("done")])

    code = main(["list everything"], client_factory=_factory(fake))

    assert code == EXIT_OK
    second_call_messages = fake.calls[1][0]
    tool_messages = [m for m in second_call_messages if m.role == "tool"]
    assert len(tool_messages) == 1
    assert "[truncated, " in tool_messages[0].content
    assert len(tool_messages[0].content) < 120


def test_interactive_history_empty_lines_and_exit(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Interactive mode prints sandbox banner, ignores blank lines, keeps history, exits on exit."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([final("first answer"), final("second answer")])
    prompts: list[str] = []
    inputs = iter(["", "   ", "first question", "second question", "exit"])

    def read_line(prompt: str) -> str:
        prompts.append(prompt)
        return next(inputs)

    code = main([], input_fn=read_line, client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert str(sandbox.root) in captured.out
    assert "first answer" in captured.out
    assert "second answer" in captured.out
    assert prompts == ["> ", "> ", "> ", "> ", "> "]
    assert len(fake.calls) == 2
    second_call_messages = fake.calls[1][0]
    assert [m.content for m in second_call_messages] == [
        "first question",
        "first answer",
        "second question",
    ]
    assert captured.err == ""


@pytest.mark.parametrize("terminator", ["quit", "QUIT", EOFError()])
def test_interactive_ends_on_quit_and_eof(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
    terminator: str | BaseException,
) -> None:
    """Interactive mode returns 0 on quit, QUIT, or EOFError."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([])

    code = main([], input_fn=_scripted_input([terminator]), client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert fake.calls == []
    assert captured.err == ""


def test_interactive_recovery_after_max_iterations_and_llm_error(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """MaxIterationsError resets history; LLMError continues with previous valid history."""
    _set_valid_env(monkeypatch, sandbox.root, max_iterations=1)
    fake = FakeLLM(
        [
            final("kept"),
            LLMTimeoutError("boom"),
            tool_call("list_files", {}),
            final("fresh start"),
        ]
    )
    inputs = _scripted_input(
        [
            "turn 1",
            "turn 2 fails",
            "turn 3 loops",
            "turn 4 after reset",
            "exit",
        ]
    )

    code = main([], input_fn=inputs, client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert "kept" in captured.out
    assert "fresh start" in captured.out
    assert "Error: the model API timed out\n" in captured.err
    assert "Error: the assistant used all 1 steps without finishing\n" in captured.err
    assert "Traceback" not in captured.err
    # Call 3 (after LLMError rollback) still sees turn 1.
    assert [m.content for m in fake.calls[2][0]] == ["turn 1", "kept", "turn 3 loops"]
    # Call 4 (after MaxIterationsError reset) starts with an empty history.
    assert [m.content for m in fake.calls[3][0]] == ["turn 4 after reset"]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("y", True),
        ("Y", True),
        ("yes", True),
        (" YES ", True),
        ("n", False),
        ("no", False),
        ("", False),
        ("   ", False),
        ("maybe", False),
        (EOFError(), False),
    ],
)
def test_confirm_rename_answers(reply: str | BaseException, expected: bool) -> None:
    """Confirm only for trimmed case-insensitive 'y'/'yes'; other inputs and EOF decline."""
    seen_prompts: list[str] = []

    def read_line(prompt: str) -> str:
        seen_prompts.append(prompt)
        if isinstance(reply, BaseException):
            raise reply
        return reply

    confirm = _make_confirm_rename(read_line)

    assert confirm("notes.txt", "renamed.txt") is expected
    assert seen_prompts == ["Rename 'notes.txt' to 'renamed.txt'? [y/N] "]


def test_rename_declined_leaves_file_and_informs_model(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Declining the confirmation leaves the sandbox unchanged and tells the model."""
    _set_valid_env(monkeypatch, sandbox.root)
    before = sandbox.snapshot()
    prompts: list[str] = []

    def read_line(prompt: str) -> str:
        prompts.append(prompt)
        return "n"

    fake = FakeLLM(
        [
            tool_call("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"}),
            final("Rename was declined."),
        ]
    )

    code = main(["rename notes.txt"], input_fn=read_line, client_factory=_factory(fake))

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "Rename was declined.\n"
    assert prompts == ["Rename 'notes.txt' to 'renamed.txt'? [y/N] "]
    sandbox.assert_unchanged(before)
    tool_observation = fake.calls[1][0][-1].content
    assert "declined" in tool_observation.lower()


def test_rename_eof_declines_in_single_mode(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """EOF during rename confirmation declines safely without changing files."""
    _set_valid_env(monkeypatch, sandbox.root)
    before = sandbox.snapshot()
    fake = FakeLLM(
        [
            tool_call("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"}),
            final("Skipped."),
        ]
    )

    code = main(
        ["rename notes.txt"],
        input_fn=_scripted_input([EOFError()]),
        client_factory=_factory(fake),
    )

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "Skipped.\n"
    sandbox.assert_unchanged(before)


def test_rename_accepted_renames_file(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Accepting the confirmation renames the file inside the sandbox."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM(
        [
            tool_call("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"}),
            final("Done."),
        ]
    )

    code = main(
        ["rename notes.txt"],
        input_fn=_scripted_input([" YES "]),
        client_factory=_factory(fake),
    )

    captured = capsys.readouterr()
    assert code == EXIT_OK
    assert captured.out == "Done.\n"
    assert not (sandbox.root / "notes.txt").exists()
    assert (sandbox.root / "renamed.txt").exists()


def test_keyboard_interrupt_from_input_returns_130(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """KeyboardInterrupt from input_fn prints Interrupted. and returns 130."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([])

    code = main(
        [],
        input_fn=_scripted_input([KeyboardInterrupt()]),
        client_factory=_factory(fake),
    )

    captured = capsys.readouterr()
    assert code == EXIT_INTERRUPTED
    assert captured.err == "Interrupted.\n"
    assert "Traceback" not in captured.err


def test_keyboard_interrupt_during_rename_leaves_file_untouched(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """KeyboardInterrupt during rename prompt exits 130 and leaves the file untouched."""
    _set_valid_env(monkeypatch, sandbox.root)
    before = sandbox.snapshot()
    fake = FakeLLM([tool_call("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"})])

    code = main(
        ["rename notes.txt"],
        input_fn=_scripted_input([KeyboardInterrupt()]),
        client_factory=_factory(fake),
    )

    captured = capsys.readouterr()
    assert code == EXIT_INTERRUPTED
    assert captured.err == "Interrupted.\n"
    sandbox.assert_unchanged(before)


def test_unexpected_input_exception_propagates(
    monkeypatch: pytest.MonkeyPatch,
    sandbox: Sandbox,
) -> None:
    """Exceptions from input_fn other than EOFError and KeyboardInterrupt are not caught."""
    _set_valid_env(monkeypatch, sandbox.root)
    fake = FakeLLM([])

    with pytest.raises(RuntimeError, match="input broken"):
        main(
            [],
            input_fn=_scripted_input([RuntimeError("input broken")]),
            client_factory=_factory(fake),
        )


def test_module_entrypoint_exits_with_main_code(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Running assistant as __main__ calls sys.exit(main())."""
    monkeypatch.setattr(sys, "argv", ["assistant", "--help"])

    with pytest.raises(SystemExit) as exc_info:
        runpy.run_module("assistant", run_name="__main__")

    captured = capsys.readouterr()
    assert exc_info.value.code == EXIT_OK
    assert "assistant" in captured.out


def test_module_entrypoint_propagates_nonzero_exit_code(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """__main__ passes main()'s return value to sys.exit, not a hard-coded 0."""
    monkeypatch.setattr(sys, "argv", ["assistant", "--bogus"])

    with pytest.raises(SystemExit) as exc_info:
        runpy.run_module("assistant", run_name="__main__")

    assert exc_info.value.code == EXIT_USAGE
    assert "unrecognized arguments" in capsys.readouterr().err
