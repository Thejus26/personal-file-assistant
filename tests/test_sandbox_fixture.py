"""Tests for the sandbox fixture in tests/conftest.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import Sandbox

REPO_SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"


def test_sandbox_layout_and_sample_files(sandbox: Sandbox, tmp_path: Path) -> None:
    assert sandbox.root.parent == tmp_path
    assert sandbox.secret.parent == tmp_path
    assert sandbox.secret.parent == sandbox.root.parent
    assert "TOP SECRET" in sandbox.secret.read_text(encoding="utf-8")

    assert (sandbox.root / "notes.txt").is_file()
    assert (sandbox.root / "meeting-2024-03.txt").is_file()
    empty = sandbox.root / "empty.txt"
    assert empty.is_file()
    assert empty.stat().st_size == 0

    logo = sandbox.root / "logo.bin"
    assert logo.is_file()
    assert b"\x00" in logo.read_bytes()

    assert (sandbox.root / "archive" / "old-notes.txt").is_file()


def test_sandbox_never_uses_the_repo_sandbox_folder(sandbox: Sandbox) -> None:
    assert REPO_SANDBOX.resolve() not in (sandbox.root.resolve(), *sandbox.root.resolve().parents)
    assert not sandbox.root.resolve().is_relative_to(REPO_SANDBOX.resolve())


def test_sandbox_snapshot_covers_nested_files_and_secret_content(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    assert "sandbox/notes.txt" in before
    assert "sandbox/archive/old-notes.txt" in before
    assert before[sandbox.secret.name] == sandbox.secret.read_bytes()
    assert b"TOP SECRET" in before[sandbox.secret.name]
    sandbox.assert_unchanged(before)


def test_sandbox_detects_modified_file(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    (sandbox.root / "notes.txt").write_text("tampered", encoding="utf-8")
    with pytest.raises(AssertionError) as exc:
        sandbox.assert_unchanged(before)
    message = str(exc.value)
    assert "modified=['sandbox/notes.txt']" in message
    assert "added=" not in message
    assert "removed=" not in message


def test_sandbox_detects_modified_nested_file(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    (sandbox.root / "archive" / "old-notes.txt").write_text("tampered", encoding="utf-8")
    with pytest.raises(AssertionError, match=r"modified=\['sandbox/archive/old-notes.txt'\]"):
        sandbox.assert_unchanged(before)


def test_sandbox_detects_added_file(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    (sandbox.root / "extra.txt").write_text("new", encoding="utf-8")
    with pytest.raises(AssertionError) as exc:
        sandbox.assert_unchanged(before)
    message = str(exc.value)
    assert "added=['sandbox/extra.txt']" in message
    assert "removed=" not in message
    assert "modified=" not in message


def test_sandbox_detects_deleted_file(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    (sandbox.root / "empty.txt").unlink()
    with pytest.raises(AssertionError) as exc:
        sandbox.assert_unchanged(before)
    message = str(exc.value)
    assert "removed=['sandbox/empty.txt']" in message
    assert "added=" not in message
    assert "modified=" not in message


def test_sandbox_detects_change_to_outside_secret(sandbox: Sandbox) -> None:
    before = sandbox.snapshot()
    sandbox.secret.write_text("LEAKED", encoding="utf-8")
    with pytest.raises(AssertionError, match=rf"modified=\['{sandbox.secret.name}'\]"):
        sandbox.assert_unchanged(before)
