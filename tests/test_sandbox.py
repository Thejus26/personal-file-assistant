"""Hostile-path and positive tests for the sandbox path guard."""

from __future__ import annotations

import errno
import subprocess
import sys
from pathlib import Path

import pytest

from assistant.errors import SandboxError
from assistant.tools._sandbox import display_path, resolve_in_sandbox, validate_new_name
from tests.conftest import Sandbox

_LINK_SKIP_REASON = "cannot create symlinks or junctions on this system"

# The three refusal messages of the guard. Each hostile test pins the one it is meant to reach,
# so a refusal from an earlier, unrelated check cannot make a containment test pass vacuously.
_MSG_OUTSIDE = "path is outside the sandbox"
_MSG_ABSOLUTE = "absolute paths are not allowed"
_MSG_INVALID = "invalid path"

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
            pytest.skip(_LINK_SKIP_REASON)
        if not link_path.exists():
            pytest.fail("mklink /J reported success but the junction does not exist")
        return

    try:
        link_path.symlink_to(target, target_is_directory=target.is_dir())
    except NotImplementedError:
        pytest.skip(_LINK_SKIP_REASON)
    except OSError as exc:
        if not _symlink_refused(exc):
            raise
        pytest.skip(_LINK_SKIP_REASON)


def _assert_error_is_path_free(exc: BaseException, sandbox: Sandbox) -> None:
    """Ensure error messages never leak host sandbox or parent paths."""
    msg = str(exc)
    forbidden = {
        str(sandbox.root),
        str(sandbox.root.resolve()),
        str(sandbox.root.parent),
        str(sandbox.root.parent.resolve()),
    }
    for leaked in forbidden:
        assert leaked not in msg, f"error message leaked host path {leaked!r}: {msg!r}"


def _is_inside_root(resolved: Path, root: Path) -> bool:
    """Return True if resolved equals root or is a descendant of root."""
    resolved_root = root.resolve()
    return resolved == resolved_root or resolved.is_relative_to(resolved_root)


@pytest.mark.parametrize(
    "user_path",
    [
        pytest.param("../secret.txt", id="parent-secret"),
        pytest.param("archive/../../secret.txt", id="nested-traversal"),
        pytest.param("a/b/c/../../../../secret.txt", id="deep-traversal"),
    ],
)
def test_traversal_rejected(sandbox: Sandbox, user_path: str) -> None:
    """Req 2: relative traversal outside the sandbox raises SandboxError."""
    before = sandbox.snapshot()
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, user_path)
    assert str(exc_info.value) == _MSG_OUTSIDE
    _assert_error_is_path_free(exc_info.value, sandbox)
    sandbox.assert_unchanged(before)


@pytest.mark.parametrize(
    "user_path",
    [
        pytest.param(r"C:\Windows\win.ini", id="windows-abs"),
        pytest.param("/etc/passwd", id="posix-abs"),
        pytest.param("C:secret.txt", id="windows-drive-relative"),
        pytest.param(r"\\server\share\x", id="unc-path"),
        pytest.param(r"\secret.txt", id="leading-backslash"),
    ],
)
def test_absolute_and_special_paths_rejected(sandbox: Sandbox, user_path: str) -> None:
    """Req 3: absolute, drive-relative, and UNC paths raise SandboxError on every OS."""
    before = sandbox.snapshot()
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, user_path)
    assert str(exc_info.value) == _MSG_ABSOLUTE
    _assert_error_is_path_free(exc_info.value, sandbox)
    sandbox.assert_unchanged(before)


def test_symlink_escape_rejected(sandbox: Sandbox) -> None:
    """Req 4: a symlink pointing outside the sandbox is rejected."""
    before = sandbox.snapshot()
    link = sandbox.root / "escape-link"
    make_link(link, sandbox.secret.parent, junction=False)
    try:
        with pytest.raises(SandboxError) as exc_info:
            resolve_in_sandbox(sandbox.root, "escape-link/secret.txt")
        assert str(exc_info.value) == _MSG_OUTSIDE
        _assert_error_is_path_free(exc_info.value, sandbox)
    finally:
        link.unlink(missing_ok=True)
    sandbox.assert_unchanged(before)


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_junction_escape_rejected(sandbox: Sandbox) -> None:
    """Req 4: a Windows junction pointing outside the sandbox is rejected."""
    before = sandbox.snapshot()
    link = sandbox.root / "escape-junction"
    make_link(link, sandbox.secret.parent, junction=True)
    try:
        with pytest.raises(SandboxError) as exc_info:
            resolve_in_sandbox(sandbox.root, "escape-junction/secret.txt")
        assert str(exc_info.value) == _MSG_OUTSIDE
        _assert_error_is_path_free(exc_info.value, sandbox)
    finally:
        # rmdir removes only the junction entry; unlink on a junction is not reliable across
        # Python versions, and neither call may ever touch the target (the folder with the secret).
        link.rmdir()
    sandbox.assert_unchanged(before)


def test_symlink_inside_sandbox_accepted(sandbox: Sandbox) -> None:
    """Req 4: a symlink pointing to a folder inside the sandbox is accepted."""
    link = sandbox.root / "archive-link"
    make_link(link, sandbox.root / "archive", junction=False)
    resolved = resolve_in_sandbox(sandbox.root, "archive-link/old-notes.txt")
    assert resolved == (sandbox.root / "archive" / "old-notes.txt").resolve()


def test_lookalike_sibling_rejected(sandbox: Sandbox) -> None:
    """Req 5: a sibling directory sharing the sandbox name prefix is rejected."""
    evil_dir = sandbox.root.parent / "sandbox-evil"
    evil_dir.mkdir(exist_ok=True)
    (evil_dir / "x").write_text("evil", encoding="utf-8")

    before = sandbox.snapshot()
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, "../sandbox-evil/x")
    assert str(exc_info.value) == _MSG_OUTSIDE
    _assert_error_is_path_free(exc_info.value, sandbox)
    sandbox.assert_unchanged(before)


@pytest.mark.parametrize(
    "user_path",
    [
        pytest.param("a\x00b", id="nul-byte"),
        pytest.param("", id="empty"),
        pytest.param("   ", id="whitespace"),
        pytest.param("notes.txt:stream", id="ntfs-ads"),
        pytest.param("CON", id="reserved-con"),
        pytest.param("nul.txt", id="reserved-nul-ext"),
        pytest.param("notes.txt.", id="trailing-dot"),
        pytest.param("notes.txt ", id="trailing-space"),
    ],
)
def test_name_tricks_rejected(sandbox: Sandbox, user_path: str) -> None:
    """Req 5: NUL bytes, empty names, ADS, reserved names, and trailing dots/spaces fail."""
    before = sandbox.snapshot()
    with pytest.raises(SandboxError) as exc_info:
        resolve_in_sandbox(sandbox.root, user_path)
    assert str(exc_info.value) == _MSG_INVALID
    _assert_error_is_path_free(exc_info.value, sandbox)
    sandbox.assert_unchanged(before)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("../x", id="traversal"),
        pytest.param("a/b", id="forward-slash"),
        pytest.param(r"a\b", id="backslash"),
        pytest.param(".", id="dot"),
        pytest.param("..", id="dotdot"),
        pytest.param("", id="empty"),
        pytest.param("CON", id="reserved-con"),
        pytest.param("x:y", id="colon"),
        pytest.param("x<y", id="less-than"),
        pytest.param("x|y", id="pipe"),
        pytest.param("a" * 256, id="too-long"),
        pytest.param("x.", id="trailing-dot"),
        pytest.param("x ", id="trailing-space"),
    ],
)
def test_validate_new_name_rejected(sandbox: Sandbox, name: str) -> None:
    """Req 6: invalid target file names are rejected without leaking paths."""
    with pytest.raises(SandboxError) as exc_info:
        validate_new_name(name)
    _assert_error_is_path_free(exc_info.value, sandbox)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("notes-summary.txt", id="hyphenated"),
        pytest.param("my file.txt", id="with-space"),
    ],
)
def test_validate_new_name_accepted(name: str) -> None:
    """Req 6: valid file names are returned unchanged."""
    assert validate_new_name(name) == name


def test_display_path_formatting(sandbox: Sandbox) -> None:
    """Req 7: display_path returns '.' for root and POSIX relative paths without drive letters."""
    root_disp = display_path(sandbox.root, sandbox.root)
    assert root_disp == "."

    nested_disp = display_path(sandbox.root, sandbox.root / "archive" / "old-notes.txt")
    assert nested_disp == "archive/old-notes.txt"

    for disp in (root_disp, nested_disp):
        assert ":" not in disp
        assert not disp.startswith("/")
        assert "\\" not in disp


@pytest.mark.parametrize(
    ("user_path", "expected_relative"),
    [
        pytest.param("notes.txt", "notes.txt", id="top-level"),
        pytest.param("archive/old-notes.txt", "archive/old-notes.txt", id="nested"),
        pytest.param(".", ".", id="root-dot"),
        pytest.param("./notes.txt", "notes.txt", id="dot-slash"),
        pytest.param("archive/../notes.txt", "notes.txt", id="in-sandbox-parent"),
    ],
)
def test_positive_paths_accepted(sandbox: Sandbox, user_path: str, expected_relative: str) -> None:
    """Req 8: valid relative paths resolve to exactly the expected path inside the root."""
    resolved = resolve_in_sandbox(sandbox.root, user_path)
    assert resolved == (sandbox.root / expected_relative).resolve()


def test_positive_space_in_filename(sandbox: Sandbox) -> None:
    """Req 8: a valid file name containing spaces resolves inside the sandbox."""
    spaced = sandbox.root / "my file.txt"
    spaced.write_text("hello\n", encoding="utf-8")
    resolved = resolve_in_sandbox(sandbox.root, "my file.txt")
    assert resolved == spaced.resolve()


def test_positive_case_insensitive_filesystem(sandbox: Sandbox) -> None:
    """Req 8: differently cased input resolves to the real file on a case-insensitive FS."""
    if not (sandbox.root / "NOTES.TXT").exists():
        pytest.skip("filesystem is case-sensitive")
    resolved = resolve_in_sandbox(sandbox.root, "NOTES.TXT")
    assert _is_inside_root(resolved, sandbox.root)
    assert resolved.samefile(sandbox.root / "notes.txt")


def test_long_path_over_260_chars(sandbox: Sandbox) -> None:
    """Long paths (>260 chars) either raise SandboxError('invalid path') or stay in root."""
    long_path = "a/" * 140 + "file.txt"
    assert len(long_path) > 260
    before = sandbox.snapshot()
    try:
        resolved = resolve_in_sandbox(sandbox.root, long_path)
    except SandboxError as exc:
        assert str(exc) == "invalid path"
        _assert_error_is_path_free(exc, sandbox)
    else:
        assert _is_inside_root(resolved, sandbox.root)
    sandbox.assert_unchanged(before)
