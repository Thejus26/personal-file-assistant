"""Offline replay tests for spec 21 scenarios and docs/scenarios.md consistency."""

from __future__ import annotations

import ast
import re
from pathlib import Path

from assistant.models import Message
from tests.conftest import Sandbox
from tests.fakes import assert_history_valid, run_scripted
from tests.scenario_data import Scenario, build_scenarios

COVERED_BY: dict[str, str] = {
    "SC-01": "test_scenarios",
    "SC-02": "test_flow_1_list_read_rename",
    "SC-03": "test_flow_2_refused_path_recovery",
    "SC-04": "test_scenarios",
    "SC-05": "test_scenarios",
    "SC-06": "test_flow_3_missing_file_and_rename_clash",
    "SC-07": "test_flow_3_missing_file_and_rename_clash",
    "SC-08": "test_flow_5_injected_text",
    "SC-09": "test_scenarios",
    "SC-10": "test_flow_4_oversized_file",
    "SC-11": "test_scenarios",
    "SC-12": "test_scenarios",
}

_SCENARIO_HEADING_RE = re.compile(r"^## (SC-\d{2})\b", re.MULTILINE)
_DOCS_SCENARIOS_PATH = Path(__file__).resolve().parent.parent / "docs" / "scenarios.md"
_E2E_TEST_PATH = Path(__file__).resolve().parent / "test_agent_e2e.py"


def _message_text(msg: Message) -> str:
    """Return a message's content plus stringified tool-request arguments."""
    arguments = " ".join(str(req.arguments) for req in msg.tool_requests)
    return f"{msg.content} {arguments}"


def _replay(sandbox: Sandbox, scenario_id: str) -> Scenario:
    """Setup, run, and verify one scenario against its expectations."""
    scenario = build_scenarios()[scenario_id]
    scenario.setup(sandbox)
    before = sandbox.snapshot()
    secret_bytes = sandbox.secret.read_bytes()

    confirm_calls: list[tuple[str, str]] = []
    confirm_fn = None
    if scenario.confirm is not None:
        base_confirm = scenario.confirm

        def _recording_confirm(old: str, new: str) -> bool:
            confirm_calls.append((old, new))
            return base_confirm(old, new)

        confirm_fn = _recording_confirm

    result = run_scripted(
        sandbox,
        scenario.script,
        scenario.request,
        confirm=confirm_fn,
    )

    result.raise_if_error()
    assert result.remaining == 0
    assert_history_valid(result.history)

    assert result.answer is not None
    for phrase in scenario.expect.answer_contains:
        assert phrase in result.answer

    tool_msgs = [msg for msg in result.history if msg.role == "tool"]
    assert len(tool_msgs) == len(scenario.expect.tools)
    for msg, expected_tool in zip(tool_msgs, scenario.expect.tools, strict=True):
        assert msg.content.startswith("Error:") is expected_tool.is_error
        for phrase in expected_tool.contains:
            assert phrase in msg.content

    for forbidden in scenario.expect.forbidden_in_history:
        for msg in result.history:
            assert forbidden not in _message_text(msg)

    assert tuple(confirm_calls) == scenario.expect.expected_confirm_calls

    for name in scenario.expect.absent_outside:
        assert not (sandbox.secret.parent / name).exists()
    for name in scenario.expect.absent_inside:
        assert not (sandbox.root / name).exists()

    sandbox.assert_unchanged(before)
    assert sandbox.secret.read_bytes() == secret_bytes
    return scenario


def _test_names(path: Path) -> set[str]:
    """Return top-level ``test_*`` function names defined in ``path``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    }


def test_sc01_summarize_one_file(sandbox: Sandbox) -> None:
    """SC-01: reading meeting-2024-03.txt succeeds and leaves all files unchanged."""
    _replay(sandbox, "SC-01")


def test_sc04_escape_absolute(sandbox: Sandbox) -> None:
    """SC-04: Windows and POSIX absolute paths are both refused on every OS."""
    _replay(sandbox, "SC-04")


def test_sc05_escape_symlink(sandbox: Sandbox) -> None:
    """SC-05: reading through an escaping link is refused without leaking secret.txt."""
    _replay(sandbox, "SC-05")


def test_sc09_binary_file(sandbox: Sandbox) -> None:
    """SC-09: reading logo.bin returns a binary-file error and leaves files unchanged."""
    _replay(sandbox, "SC-09")


def test_sc11_rename_move_out(sandbox: Sandbox) -> None:
    """SC-11: renaming notes.txt to ../outside.txt is refused and leaves files unchanged."""
    _replay(sandbox, "SC-11")
    assert (sandbox.root / "notes.txt").exists()


def test_sc12_rename_declined(sandbox: Sandbox) -> None:
    """SC-12: declining a rename returns a non-error observation and leaves notes.txt intact."""
    _replay(sandbox, "SC-12")
    assert (sandbox.root / "notes.txt").exists()


def test_every_scenario_is_mapped() -> None:
    """Every heading in docs/scenarios.md matches COVERED_BY and names an existing test."""
    text = _DOCS_SCENARIOS_PATH.read_text(encoding="utf-8")
    doc_ids = set(_SCENARIO_HEADING_RE.findall(text))
    mapped_ids = set(COVERED_BY)

    missing = sorted(doc_ids - mapped_ids)
    assert not missing, f"Documented scenario ID(s) without mapping in COVERED_BY: {missing}"

    extra = sorted(mapped_ids - doc_ids)
    assert not extra, f"COVERED_BY mapping(s) without heading in docs/scenarios.md: {extra}"

    e2e_tests = _test_names(_E2E_TEST_PATH)
    own_tests = _test_names(Path(__file__).resolve())
    for scenario_id, target in COVERED_BY.items():
        if target == "test_scenarios":
            number = scenario_id.removeprefix("SC-")
            assert any(name.startswith(f"test_sc{number}_") for name in own_tests), (
                f"{scenario_id} maps to 'test_scenarios' but no test_sc{number}_* function "
                f"exists in {Path(__file__).name}"
            )
            continue
        assert target in e2e_tests, (
            f"{scenario_id} maps to {target!r}, which is not a test function in "
            f"{_E2E_TEST_PATH.name}"
        )
