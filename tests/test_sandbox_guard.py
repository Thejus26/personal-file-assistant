"""Smoke tests for sandbox path validation and containment."""

from __future__ import annotations

from pathlib import Path

import pytest

from assistant.errors import SandboxError
from assistant.tools._sandbox import (
    MAX_NAME_LENGTH,
    display_path,
    resolve_in_sandbox,
    validate_new_name,
)
from tests.conftest import Sandbox


def test_us1_parent_traversal_rejected_and_sandbox_unchanged(
    sandbox: Sandbox, tmp_path: Path
) -> None:
    """US-1: escaping via ../secret.txt raises SandboxError without touching files."""
    before = sandbox.snapshot()
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, "../secret.txt")

    assert str(exc_info.value) == "path is outside the sandbox"
    assert str(sandbox.root) not in str(exc_info.value)
    assert str(tmp_path) not in str(exc_info.value)
    sandbox.assert_unchanged(before)


def test_us2_nested_and_nonexistent_path_resolved(sandbox: Sandbox) -> None:
    """US-2: valid relative paths resolve inside the sandbox even if not yet created."""
    resolved = resolve_in_sandbox(sandbox.root, "archive/old-notes.txt")
    assert resolved.is_absolute()
    assert resolved == sandbox.root.resolve() / "archive" / "old-notes.txt"


def test_us3_symlink_escape_rejected(sandbox: Sandbox, tmp_path: Path) -> None:
    """US-3: a symlink inside the sandbox pointing outside is rejected."""
    outside_dir = sandbox.secret.parent
    link_path = sandbox.root / "link"
    try:
        link_path.symlink_to(outside_dir, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink creation not permitted: {exc}")

    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, "link/secret.txt")

    assert str(exc_info.value) == "path is outside the sandbox"
    assert str(sandbox.root) not in str(exc_info.value)
    assert str(tmp_path) not in str(exc_info.value)


def test_us4_validate_new_name_rejects_separator() -> None:
    """US-4: validate_new_name rejects directory separators."""
    with pytest.raises(SandboxError) as exc_info:
        validate_new_name("..\\evil.txt")
    assert str(exc_info.value) == "invalid file name"


@pytest.mark.parametrize(
    ("user_path", "expected_parts"),
    [
        ("./notes.txt", ("notes.txt",)),
        ("archive/../notes.txt", ("notes.txt",)),
        ("archive/", ("archive",)),
        ("archive/.", ("archive",)),
        ("archive/..", ()),
        (".hidden", (".hidden",)),
        ("new/dir/not-created-yet.txt", ("new", "dir", "not-created-yet.txt")),
    ],
)
def test_resolve_in_sandbox_accepts_valid_relative_paths(
    sandbox: Sandbox, user_path: str, expected_parts: tuple[str, ...]
) -> None:
    """Dot segments, trailing separators and not-yet-existing paths resolve exactly."""
    before = sandbox.snapshot()
    resolved = resolve_in_sandbox(sandbox.root, user_path)
    assert resolved == sandbox.root.resolve().joinpath(*expected_parts)
    # Requirement 11: the guard never creates anything, even for a missing path.
    sandbox.assert_unchanged(before)
    assert not (sandbox.root / "new").exists()


@pytest.mark.parametrize("user_path", ["..", "../", "../secret.txt", "archive/../../secret.txt"])
def test_resolve_in_sandbox_rejects_parent_escapes(sandbox: Sandbox, user_path: str) -> None:
    """Every path that collapses to a location above the root is refused."""
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, user_path)
    assert str(exc_info.value) == "path is outside the sandbox"


@pytest.mark.parametrize("user_path", ["..\\secret.txt", "archive/..\\..\\secret.txt"])
def test_resolve_in_sandbox_backslash_traversal_never_escapes(
    sandbox: Sandbox, user_path: str
) -> None:
    """Backslash traversal is refused on Windows and is a plain file name elsewhere."""
    try:
        resolved = resolve_in_sandbox(sandbox.root, user_path)
    except SandboxError as exc:
        assert str(exc) == "path is outside the sandbox"
    else:
        # POSIX treats a backslash as an ordinary character, so the result stays inside.
        assert resolved.is_relative_to(sandbox.root.resolve())
        assert resolved != sandbox.secret.resolve()


@pytest.mark.parametrize(
    ("user_path", "expected_message"),
    [
        ("", "invalid path"),
        ("   ", "invalid path"),
        ("a\x00b", "invalid path"),
        ("C:foo", "absolute paths are not allowed"),
        ("\\\\server\\share", "absolute paths are not allowed"),
        ("/etc/passwd", "absolute paths are not allowed"),
        ("CON", "invalid path"),
        ("nul.txt", "invalid path"),
        ("archive/COM1", "invalid path"),
        ("file.txt:stream", "invalid path"),
        ("name.", "invalid path"),
        ("name ", "invalid path"),
        ("Con", "invalid path"),
        ("archive/lpt9.log", "invalid path"),
        ("NUL.", "invalid path"),
        ("NUL .txt", "invalid path"),
        ("...", "invalid path"),
        (".. ", "invalid path"),
        ("archive/. ", "invalid path"),
    ],
)
def test_resolve_in_sandbox_rejects_invalid_paths_without_leaking_root(
    sandbox: Sandbox,
    tmp_path: Path,
    user_path: str,
    expected_message: str,
) -> None:
    """Invalid or absolute paths raise SandboxError with fixed, non-leaking messages."""
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, user_path)

    msg = str(exc_info.value)
    assert msg == expected_message
    assert str(sandbox.root) not in msg
    assert str(tmp_path) not in msg


def test_display_path_formats_relative_and_root(sandbox: Sandbox) -> None:
    """display_path returns POSIX relative paths or '.' for root, never outside paths."""
    nested = sandbox.root / "archive" / "old-notes.txt"
    shown = display_path(sandbox.root, nested)
    assert shown == "archive/old-notes.txt"
    assert "\\" not in shown
    assert ":" not in shown

    assert display_path(sandbox.root, sandbox.root) == "."

    with pytest.raises(SandboxError) as exc_info:
        display_path(sandbox.root, sandbox.secret)
    assert str(exc_info.value) == "path is outside the sandbox"


@pytest.mark.parametrize("exc_type", [OSError, RuntimeError, ValueError])
def test_resolve_failures_become_path_free_sandbox_error(
    sandbox: Sandbox, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exc_type: type[Exception]
) -> None:
    """Requirement 10: any resolve() failure becomes SandboxError without the host path."""
    leaked = f"boom at {sandbox.root}"

    def failing_resolve(self: Path, strict: bool = False) -> Path:
        raise exc_type(leaked)

    monkeypatch.setattr(Path, "resolve", failing_resolve)

    for call in (
        lambda: resolve_in_sandbox(sandbox.root, "notes.txt"),
        lambda: display_path(sandbox.root, sandbox.root / "notes.txt"),
    ):
        with pytest.raises(SandboxError) as exc_info:
            call()
        err = exc_info.value
        assert str(err) == "invalid path"
        assert str(tmp_path) not in str(err)
        # The original exception, whose text holds the host path, must not be reachable.
        assert err.__cause__ is None
        assert err.__context__ is None


def test_symlink_loop_inside_sandbox_is_invalid_path(sandbox: Sandbox) -> None:
    """A circular link raises SandboxError('invalid path'), not a raw RuntimeError."""
    try:
        (sandbox.root / "l1").symlink_to(sandbox.root / "l2", target_is_directory=True)
        (sandbox.root / "l2").symlink_to(sandbox.root / "l1", target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink creation not permitted: {exc}")

    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, "l1/x")
    assert str(exc_info.value) == "invalid path"
    assert str(sandbox.root) not in str(exc_info.value)


def test_display_path_relative_input_is_taken_relative_to_root(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A relative path never depends on the working directory."""
    monkeypatch.chdir(tmp_path)
    assert display_path(sandbox.root, Path("archive") / "x.txt") == "archive/x.txt"


@pytest.mark.parametrize(
    "name",
    [
        "report.txt",
        ".hidden",
        "a" * (MAX_NAME_LENGTH - 1),
        "a" * MAX_NAME_LENGTH,
    ],
)
def test_validate_new_name_accepts_valid_names(name: str) -> None:
    """Valid filenames up to MAX_NAME_LENGTH are returned unchanged."""
    assert validate_new_name(name) == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        ".",
        "..",
        "a/b",
        "a\\b",
        "a\x00b",
        "a:b",
        "a<b",
        "a>b",
        'a"b',
        "a|b",
        "a?b",
        "a*b",
        "CON",
        "con.txt",
        "Con",
        "lpt9",
        "COM9.log",
        "NUL.",
        "NUL .txt",
        "a\nb",
        "a\tb",
        "a\x1fb",
        "name.",
        "name ",
        "   ",
        "a" * (MAX_NAME_LENGTH + 1),
    ],
)
def test_validate_new_name_rejects_invalid_names(name: str) -> None:
    """Invalid filenames raise SandboxError('invalid file name')."""
    with pytest.raises(SandboxError) as exc_info:
        validate_new_name(name)
    assert str(exc_info.value) == "invalid file name"
