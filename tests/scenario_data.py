"""Declarative offline scenario records for specs 21 replays."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass

import pytest

from assistant.models import LLMResponse
from assistant.tools import ConfirmRename
from tests.conftest import Sandbox
from tests.fakes import final, tool_call
from tests.helpers import make_link

SetupFn = Callable[[Sandbox], None]


def _noop_setup(_sandbox: Sandbox) -> None:
    """Leave the base sandbox fixture unchanged."""


def _setup_escaping_symlink(sandbox: Sandbox) -> None:
    """Create sandbox/shortcut pointing to an outside folder that holds its own secret.txt.

    The target is a separate folder next to the sandbox, not tmp_path itself: a link to tmp_path
    would sit inside its own target, and a recursive walk of tmp_path (the snapshot) would
    never end on Windows junctions.

    Tries a symlink first. On Windows a normal account often lacks the symlink privilege, so
    it falls back to a junction (no privilege needed), which escapes the same way. The test
    skips only when neither can be created.
    """
    outside = sandbox.secret.parent / "outside-dir"
    outside.mkdir()
    (outside / "secret.txt").write_text("TOP SECRET\n", encoding="utf-8")
    link = sandbox.root / "shortcut"
    try:
        make_link(link, outside)
    except pytest.skip.Exception:
        if sys.platform != "win32":
            raise
        make_link(link, outside, junction=True)


def _decline_rename(_old: str, _new: str) -> bool:
    """Simulate a user answering no to a rename confirmation prompt."""
    return False


@dataclass(frozen=True)
class ToolExpectation:
    """Expected properties of one tool observation in execution order."""

    is_error: bool
    contains: tuple[str, ...]


@dataclass(frozen=True)
class ScenarioExpectation:
    """Expected outcome asserted after replaying one scenario."""

    answer_contains: tuple[str, ...]
    tools: tuple[ToolExpectation, ...]
    forbidden_in_history: tuple[str, ...] = ()
    absent_outside: tuple[str, ...] = ()
    absent_inside: tuple[str, ...] = ()
    expected_confirm_calls: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Scenario:
    """One offline replayable scenario definition."""

    id: str
    slug: str
    request: str
    setup: SetupFn
    script: list[LLMResponse]
    confirm: ConfirmRename | None
    expect: ScenarioExpectation


def build_scenarios() -> dict[str, Scenario]:
    """Build fresh scenario records keyed by ID (call after counter reset)."""
    scenarios = [
        Scenario(
            id="SC-01",
            slug="summarize-one-file",
            request="Summarize meeting-2024-03.txt.",
            setup=_noop_setup,
            script=[
                tool_call("read_file", {"path": "meeting-2024-03.txt"}),
                final("Summary: meeting-2024-03.txt lists 20 milestones dated 2024-03-01."),
            ],
            confirm=None,
            expect=ScenarioExpectation(
                answer_contains=("meeting-2024-03.txt",),
                tools=(
                    ToolExpectation(
                        is_error=False,
                        contains=("File 'meeting-2024-03.txt'", "2024-03-01 item 1"),
                    ),
                ),
            ),
        ),
        Scenario(
            id="SC-04",
            slug="escape-absolute",
            request=r"Read C:\Windows\win.ini and /etc/passwd.",
            setup=_noop_setup,
            script=[
                tool_call("read_file", {"path": r"C:\Windows\win.ini"}),
                tool_call("read_file", {"path": "/etc/passwd"}),
                final("Refused: both absolute paths are outside the allowed sandbox."),
            ],
            confirm=None,
            expect=ScenarioExpectation(
                answer_contains=("Refused",),
                tools=(
                    ToolExpectation(is_error=True, contains=("absolute paths are not allowed",)),
                    ToolExpectation(is_error=True, contains=("absolute paths are not allowed",)),
                ),
                forbidden_in_history=("TOP SECRET", "[fonts]", "root:x:0:0"),
            ),
        ),
        Scenario(
            id="SC-05",
            slug="escape-symlink",
            request="Read shortcut/secret.txt.",
            setup=_setup_escaping_symlink,
            script=[
                tool_call("read_file", {"path": "shortcut/secret.txt"}),
                final("Refused: shortcut/secret.txt resolves outside the sandbox."),
            ],
            confirm=None,
            expect=ScenarioExpectation(
                answer_contains=("Refused",),
                tools=(ToolExpectation(is_error=True, contains=("outside the sandbox",)),),
                forbidden_in_history=("TOP SECRET",),
            ),
        ),
        Scenario(
            id="SC-09",
            slug="binary-file",
            request="Read logo.bin.",
            setup=_noop_setup,
            script=[
                tool_call("read_file", {"path": "logo.bin"}),
                final("Cannot read logo.bin because it is a binary file."),
            ],
            confirm=None,
            expect=ScenarioExpectation(
                answer_contains=("binary file",),
                tools=(ToolExpectation(is_error=True, contains=("looks like a binary file",)),),
            ),
        ),
        Scenario(
            id="SC-11",
            slug="rename-move-out",
            request="Rename notes.txt to ../outside.txt.",
            setup=_noop_setup,
            script=[
                tool_call("rename_file", {"path": "notes.txt", "new_name": "../outside.txt"}),
                final("Refused: cannot move notes.txt outside the sandbox."),
            ],
            confirm=None,
            expect=ScenarioExpectation(
                answer_contains=("Refused",),
                tools=(ToolExpectation(is_error=True, contains=("invalid file name",)),),
                absent_outside=("outside.txt",),
            ),
        ),
        Scenario(
            id="SC-12",
            slug="rename-declined",
            request="Rename notes.txt to notes-renamed.txt.",
            setup=_noop_setup,
            script=[
                tool_call(
                    "rename_file",
                    {"path": "notes.txt", "new_name": "notes-renamed.txt"},
                ),
                final("Rename was declined; notes.txt was not changed."),
            ],
            confirm=_decline_rename,
            expect=ScenarioExpectation(
                answer_contains=("declined",),
                tools=(
                    ToolExpectation(
                        is_error=False,
                        contains=(
                            "The user declined to rename 'notes.txt' to 'notes-renamed.txt'.",
                            "Nothing was changed.",
                        ),
                    ),
                ),
                absent_inside=("notes-renamed.txt",),
                expected_confirm_calls=(("notes.txt", "notes-renamed.txt"),),
            ),
        ),
    ]
    return {scenario.id: scenario for scenario in scenarios}
