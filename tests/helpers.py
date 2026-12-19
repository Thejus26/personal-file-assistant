"""Shared test helpers (not fixtures)."""

from __future__ import annotations

import errno
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from assistant.models import ToolSchema
from assistant.tools.registry import ToolRegistry

LINK_SKIP_REASON = "cannot create symlinks or junctions on this system"

_WINERROR_PRIVILEGE_NOT_HELD = 1314


def _symlink_refused(exc: OSError) -> bool:
    """Return True if exc means the OS refuses to create symlinks (a missing privilege)."""
    return getattr(exc, "winerror", None) == _WINERROR_PRIVILEGE_NOT_HELD or exc.errno in (
        errno.EPERM,
        errno.EACCES,
    )


def make_link(link_path: Path, target: Path, junction: bool = False) -> None:
    """Create a symlink or Windows junction, or skip if the OS refuses.

    Only a real refusal skips. If the junction command claims success but no link exists, or a
    symlink fails for any reason other than a missing privilege, the test fails loudly so a
    broken helper is never recorded as an environment limit.
    """
    if junction:
        if sys.platform != "win32":
            pytest.skip("junctions are only supported on Windows")
        try:
            # unsafe-ok: fixed argv, test only
            subprocess.run(  # noqa: S603
                ["cmd", "/c", "mklink", "/J", str(link_path), str(target)],  # noqa: S607
                capture_output=True,
                text=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            pytest.skip(LINK_SKIP_REASON)
        if not link_path.exists():
            pytest.fail("mklink /J reported success but the junction does not exist")
        return

    try:
        link_path.symlink_to(target, target_is_directory=target.is_dir())
    except NotImplementedError:
        pytest.skip(LINK_SKIP_REASON)
    except OSError as exc:
        if not _symlink_refused(exc):
            raise
        pytest.skip(LINK_SKIP_REASON)


def make_link_of_kind(kind: str, link_path: Path, target: Path) -> None:
    """Create a ``"symlink"`` or ``"junction"`` (see ``make_link``); used to parametrize tests."""
    make_link(link_path, target, junction=kind == "junction")


def build_echo_registry(log: list[str] | None = None) -> ToolRegistry:
    """Build a minimal ToolRegistry containing one ``echo`` tool for agent tests."""
    registry = ToolRegistry()
    schema = ToolSchema(
        name="echo",
        description="Echo back the provided text.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
    )

    def _echo(args: dict[str, Any]) -> str:
        text = str(args["text"])
        if log is not None:
            log.append(text)
        return f"echo:{text}"

    registry.register(schema, _echo)
    return registry
