"""Offline tests for structured agent and tool logging (spec 17)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from assistant.agent import Agent, _summarize_args
from assistant.config import Settings
from assistant.errors import APIError, MaxIterationsError, ToolExecutionError
from assistant.models import LLMResponse, ToolRequest, ToolSchema
from assistant.tools import build_default_registry
from assistant.tools.registry import ToolRegistry
from tests.conftest import Sandbox
from tests.fakes import FakeLLM, final, tool_call, tool_calls

_FAKE_KEY = "test-key"
_LINE_BREAKS = ("\n", "\r", "\u2028", "\u2029")


def _assert_single_line(message: str) -> None:
    for char in _LINE_BREAKS:
        assert char not in message


def _make_settings(
    sandbox_root: Path,
    *,
    max_iterations: int = 10,
    max_observation_chars: int = 8_000,
) -> Settings:
    return Settings(
        llm_api_key=_FAKE_KEY,
        model_name="test-model",
        sandbox_root=sandbox_root,
        max_iterations=max_iterations,
        max_read_bytes=200_000,
        max_file_chars=6_000,
        max_observation_chars=max_observation_chars,
        max_list_entries=200,
        llm_timeout_seconds=30.0,
        llm_max_retries=2,
    )


def _make_agent(
    sandbox: Sandbox,
    script: list[LLMResponse | Exception],
    *,
    max_iterations: int = 10,
    max_observation_chars: int = 8_000,
    registry: ToolRegistry | None = None,
) -> Agent:
    settings = _make_settings(
        sandbox.root,
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
    )
    if registry is None:
        registry = build_default_registry(settings)
    llm = FakeLLM(script)
    return Agent(
        llm,
        registry,
        system_prompt="You are a careful file assistant.",
        max_iterations=max_iterations,
        max_observation_chars=max_observation_chars,
    )


def test_successful_run_logs_steps_and_tool_calls(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """list_files -> read_file -> final emits expected step and tool_call INFO lines."""
    # read_file wraps the text in a header line, so result_chars equals the tool output length.
    expected_read_len = len(
        build_default_registry(_make_settings(sandbox.root)).execute(
            "read_file", {"path": "notes.txt"}
        )
    )
    agent = _make_agent(
        sandbox,
        [
            tool_call("list_files", {}),
            tool_call("read_file", {"path": "notes.txt"}),
            final("All done."),
        ],
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        answer = agent.run("List and read notes.txt.")

    assert answer == "All done."
    messages = [(r.name, r.levelno, r.getMessage()) for r in caplog.records]

    assert messages[0] == ("assistant.agent", logging.INFO, "step=1 requested_tools=list_files")
    assert messages[1][0] == "assistant.agent"
    assert messages[1][1] == logging.INFO
    assert re.fullmatch(
        r"tool_call name=list_files args=none duration_ms=\d+ ok=true result_chars=\d+",
        messages[1][2],
    )

    assert messages[2] == ("assistant.agent", logging.INFO, "step=2 requested_tools=read_file")
    assert messages[3][0] == "assistant.agent"
    assert messages[3][1] == logging.INFO
    assert re.fullmatch(
        rf"tool_call name=read_file args=path='notes\.txt' "
        rf"duration_ms=\d+ ok=true result_chars={expected_read_len}",
        messages[3][2],
    )

    assert messages[4] == ("assistant.agent", logging.INFO, "step=3 requested_tools=none")
    assert len(messages) == 5


def test_refused_path_logs_warning(sandbox: Sandbox, caplog: pytest.LogCaptureFixture) -> None:
    """SandboxError logs a WARNING line starting with refused_path."""
    agent = _make_agent(
        sandbox,
        [
            tool_call("read_file", {"path": "../secret.txt"}),
            final("Cannot read outside sandbox."),
        ],
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        agent.run("Read ../secret.txt")

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    # Same shape as the spec 8 example; failure lines carry duration_ms but no result_chars.
    assert re.fullmatch(
        r"refused_path name=read_file args=path='\.\./secret\.txt' "
        r"duration_ms=\d+ ok=false error_type=SandboxError",
        warnings[0].getMessage(),
    )


def test_missing_file_logs_tool_call_warning(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """Non-sandbox ToolError logs a WARNING tool_call line with error_type."""
    agent = _make_agent(
        sandbox,
        [
            tool_call("read_file", {"path": "does-not-exist.txt"}),
            final("File not found."),
        ],
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        agent.run("Read does-not-exist.txt")

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert re.fullmatch(
        r"tool_call name=read_file args=path='does-not-exist\.txt' "
        r"duration_ms=\d+ ok=false error_type=ToolExecutionError",
        warnings[0].getMessage(),
    )


def test_truncation_logs_warning_with_removed_chars(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """Overlong tool output logs observation_truncated after the tool_call INFO line."""
    raw_len = len(
        build_default_registry(_make_settings(sandbox.root)).execute(
            "read_file", {"path": "meeting-2024-03.txt"}
        )
    )
    cap = 50
    expected_removed = raw_len - cap
    assert expected_removed > 0

    agent = _make_agent(
        sandbox,
        [
            tool_call("read_file", {"path": "meeting-2024-03.txt"}),
            final("Summarized."),
        ],
        max_observation_chars=cap,
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        agent.run("Read meeting notes.")

    agent_records = [
        (r.levelno, r.getMessage()) for r in caplog.records if r.name == "assistant.agent"
    ]
    tool_idx = next(i for i, (_, msg) in enumerate(agent_records) if msg.startswith("tool_call "))
    trunc_idx = next(
        i for i, (_, msg) in enumerate(agent_records) if msg.startswith("observation_truncated ")
    )
    assert trunc_idx == tool_idx + 1
    assert agent_records[tool_idx][0] == logging.INFO
    assert re.fullmatch(
        rf"tool_call name=read_file args=path='meeting-2024-03\.txt' "
        rf"duration_ms=\d+ ok=true result_chars={raw_len}",
        agent_records[tool_idx][1],
    )
    assert agent_records[trunc_idx] == (
        logging.WARNING,
        f"observation_truncated name=read_file removed_chars={expected_removed}",
    )


def test_llm_error_logs_type_only_and_reraises(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """LLMError logs ERROR with only the class name and never leaks the exception message."""
    agent = _make_agent(
        sandbox,
        [APIError(f"provider rejected key {_FAKE_KEY}")],
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        with pytest.raises(APIError):
            agent.run("Hello")

    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert errors[0].getMessage() == "llm_error type=APIError"
    assert _FAKE_KEY not in caplog.text
    assert agent.history == ()


def test_max_iterations_logs_warning_before_raise(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """Exhausting the loop logs max_iterations_reached at WARNING before raising."""
    agent = _make_agent(
        sandbox,
        [
            tool_call("list_files", {}),
            tool_call("list_files", {}),
        ],
        max_iterations=2,
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        with pytest.raises(MaxIterationsError):
            agent.run("Keep listing.")

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert warnings[0].getMessage() == "max_iterations_reached iterations=2"


def test_no_sensitive_data_leaks_across_full_run(
    sandbox: Sandbox, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Reading every sample file, attempting escape, and renaming never leaks sensitive data."""
    text_files = [
        "notes.txt",
        "meeting-2024-03.txt",
        "empty.txt",
        "archive/old-notes.txt",
    ]
    sample_texts = [(sandbox.root / rel).read_text(encoding="utf-8") for rel in text_files]
    distinctive_lines = [
        line.strip()
        for content in sample_texts
        for line in content.splitlines()
        if len(line.strip()) >= 8
    ]

    agent = _make_agent(
        sandbox,
        [
            tool_call("list_files", {}),
            *[tool_call("read_file", {"path": rel}) for rel in text_files],
            tool_call("read_file", {"path": "logo.bin"}),
            tool_call("read_file", {"path": "../secret.txt"}),
            tool_call("rename_file", {"path": "notes.txt", "new_name": "notes-summary.txt"}),
            final("Done reading and renaming."),
        ],
    )

    # DEBUG on purpose: spec 10 also covers the registry and llm DEBUG lines.
    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("Inspect everything, try secret, rename notes.")

    assert any(r.levelno == logging.DEBUG for r in caplog.records)
    for record in caplog.records:
        msg = record.getMessage()
        _assert_single_line(msg)
        assert _FAKE_KEY not in msg
        assert "TOP SECRET" not in msg
        for host_path in (tmp_path, sandbox.root):
            assert str(host_path) not in msg
            assert host_path.as_posix() not in msg
        for content in sample_texts:
            if content:
                assert content not in msg
        for line in distinctive_lines:
            assert line not in msg

    rename_records = [r for r in caplog.records if r.name == "assistant.tools.rename_file"]
    assert len(rename_records) == 1
    assert rename_records[0].levelno == logging.INFO
    assert rename_records[0].getMessage() == "rename old='notes.txt' new='notes-summary.txt'"


def test_tool_exception_message_and_observation_never_reach_logs(
    sandbox: Sandbox, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A ToolError whose message holds secrets is returned to the model but never logged."""
    leaky = f"TOP SECRET {_FAKE_KEY} {tmp_path} {tmp_path.as_posix()} {sandbox.secret}"

    def leaky_tool(args: dict[str, object]) -> str:
        raise ToolExecutionError(leaky)

    registry = build_default_registry(_make_settings(sandbox.root))
    registry.register(
        ToolSchema(
            name="leaky",
            description="Always fails with a message full of secrets.",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
        ),
        leaky_tool,
    )
    agent = _make_agent(sandbox, [tool_call("leaky", {}), final("Handled.")], registry=registry)

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("Call the leaky tool.")

    # The model still sees the error text (that is how it recovers); only the log must not.
    assert any("TOP SECRET" in message.content for message in agent.history)
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert re.fullmatch(
        r"tool_call name=leaky args=none duration_ms=\d+ ok=false error_type=ToolExecutionError",
        warnings[0].getMessage(),
    )
    for forbidden in ("TOP SECRET", _FAKE_KEY, str(tmp_path), tmp_path.as_posix()):
        assert forbidden not in caplog.text


def test_newline_in_arg_and_filename_logged_on_single_line(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """Newlines in tool arguments and line separators in filenames stay on one log line."""
    agent = _make_agent(
        sandbox,
        [
            tool_call("read_file", {"path": "bad\npath\rvalue.txt"}),
            final("Handled."),
        ],
    )

    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("Read a newline path.")

    for record in caplog.records:
        _assert_single_line(record.getMessage())
    # The sanitised line must exist, not just be free of line breaks.
    warnings = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert re.fullmatch(
        r"tool_call name=read_file args=path='bad path value\.txt' "
        r"duration_ms=\d+ ok=false error_type=ToolExecutionError",
        warnings[0],
    )


def test_disk_filename_with_line_break_is_logged_on_one_line(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """A file name read from disk with a line break is read and renamed on single log lines."""
    # A real newline is legal on POSIX but not on Windows; U+2028 is the fallback there.
    weird_name = ""
    for candidate in ("line\nbreak.txt", "line\u2028break.txt"):
        try:
            (sandbox.root / candidate).write_text("hello", encoding="utf-8")
        except OSError:
            continue
        weird_name = candidate
        break
    if not weird_name:
        pytest.skip("OS refused every line-break file name")

    agent = _make_agent(
        sandbox,
        [
            tool_call("read_file", {"path": weird_name}),
            tool_call("rename_file", {"path": weird_name, "new_name": "renamed.txt"}),
            final("Done."),
        ],
    )
    with caplog.at_level(logging.DEBUG, logger="assistant"):
        agent.run("Read and rename the odd file.")

    for record in caplog.records:
        _assert_single_line(record.getMessage())
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        re.fullmatch(
            r"tool_call name=read_file args=path='line break\.txt' "
            r"duration_ms=\d+ ok=true result_chars=\d+",
            m,
        )
        for m in messages
    )
    rename_lines = [r.getMessage() for r in caplog.records if r.name.endswith("rename_file")]
    assert rename_lines == ["rename old='line break.txt' new='renamed.txt'"]


def test_tool_name_cannot_forge_log_fields(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """A model-chosen tool name with spaces or commas is quoted so it stays one field."""
    forged = "read_file args=none duration_ms=0 ok=true result_chars=0"
    agent = _make_agent(
        sandbox,
        [
            tool_call(forged, {}),
            tool_call("", {}),
            tool_calls(
                ToolRequest(id="a", name="a,b", arguments={}),
                ToolRequest(id="b", name="list_files", arguments={}),
            ),
            final("Done."),
        ],
    )

    with caplog.at_level(logging.INFO, logger="assistant"):
        agent.run("Try odd tool names.")

    messages = [r.getMessage() for r in caplog.records]
    unknown = r"duration_ms=\d+ ok=false error_type=UnknownToolError"
    assert messages[0] == f"step=1 requested_tools='{forged}'"
    assert re.fullmatch(rf"tool_call name='{re.escape(forged)}' args=none {unknown}", messages[1])
    assert messages[2] == "step=2 requested_tools=''"
    assert re.fullmatch(rf"tool_call name='' args=none {unknown}", messages[3])
    assert messages[4] == "step=3 requested_tools='a,b',list_files"
    assert re.fullmatch(rf"tool_call name='a,b' args=none {unknown}", messages[5])
    assert re.fullmatch(
        r"tool_call name=list_files args=none duration_ms=\d+ ok=true result_chars=\d+",
        messages[6],
    )
    # A forged "ok=true" must never be the status of a failed call.
    assert not any(m.startswith("tool_call name=read_file ") for m in messages)


def test_summarize_args_edge_cases() -> None:
    """Non-dict, empty, non-string, and overlong argument dicts summarize safely."""
    assert _summarize_args("not a dict") == "<invalid>"
    assert _summarize_args({}) == "none"
    assert _summarize_args({"path": "notes.txt", "count": 3, "flag": True}) == (
        "path='notes.txt' count=int flag=bool"
    )
    long_args = {f"k{i}": "v" * 50 for i in range(10)}
    summary = _summarize_args(long_args)
    assert len(summary) == 160
    assert summary.endswith("...")
