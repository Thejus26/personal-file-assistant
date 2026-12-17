"""Shared pytest fixtures, including the isolated sandbox fixture."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.fakes import reset_call_counter


@pytest.fixture(autouse=True)
def _reset_fake_call_counter() -> None:
    """Ensure auto-generated tool_call ids start at call_1 in every test."""
    reset_call_counter()


@dataclass
class Sandbox:
    """Isolated temporary sandbox with an outside secret file for escape detection."""

    root: Path
    secret: Path

    def snapshot(self) -> dict[str, bytes]:
        """Return a mapping of relative posix paths to bytes for all files under tmp_path."""
        base = self.root.parent
        return {
            path.relative_to(base).as_posix(): path.read_bytes()
            for path in sorted(base.rglob("*"))
            if path.is_file()
        }

    def assert_unchanged(self, before: dict[str, bytes]) -> None:
        """Assert that no file under tmp_path was added, modified, or deleted."""
        after = self.snapshot()
        if after != before:
            # Only name the categories that are non-empty, so a test can tell
            # "added" from "removed" from "modified" by the message alone.
            changes = {
                "added": sorted(set(after) - set(before)),
                "removed": sorted(set(before) - set(after)),
                "modified": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
            }
            details = ", ".join(f"{kind}={paths}" for kind, paths in changes.items() if paths)
            raise AssertionError(f"Sandbox changed: {details}")


@pytest.fixture
def sandbox(tmp_path: Path) -> Sandbox:
    """Create a disposable sandbox directory with sample files and an outside secret."""
    root = tmp_path / "sandbox"
    root.mkdir()
    (root / "archive").mkdir()

    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET\n", encoding="utf-8")

    (root / "notes.txt").write_text(
        "Project ideas\n- Read files safely\n- Summarize notes\n- Rename cleanly\n",
        encoding="utf-8",
    )
    meeting_lines = [f"2024-03-01 item {i}: discuss milestone {i}" for i in range(1, 21)]
    (root / "meeting-2024-03.txt").write_text("\n".join(meeting_lines) + "\n", encoding="utf-8")
    (root / "empty.txt").write_bytes(b"")
    (root / "logo.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01\x02")
    (root / "archive" / "old-notes.txt").write_text(
        "Old note line 1\nOld note line 2\n",
        encoding="utf-8",
    )

    return Sandbox(root=root, secret=secret)
