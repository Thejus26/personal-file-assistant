"""Hostile-path and positive tests for the sandbox path guard."""

from __future__ import annotations

import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant.errors import SandboxError
from assistant.tools._sandbox import (
    display_path,
    is_link_stat,
    paths_equal,
    resolve_in_sandbox,
    validate_new_name,
)
from tests.conftest import Sandbox
from tests.helpers import make_link

# The three refusal messages of the guard. Each hostile test pins the one it is meant to reach,
# so a refusal from an earlier, unrelated check cannot make a containment test pass vacuously.
_MSG_OUTSIDE = "path is outside the sandbox"
_MSG_ABSOLUTE = "absolute paths are not allowed"
_MSG_INVALID = "invalid path"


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
        pytest.param("a\u202eb", id="right-to-left-override"),
        pytest.param("a\u200bb", id="zero-width-space"),
        pytest.param("a\u0085b", id="next-line"),
        pytest.param("a\u009bb", id="csi-control"),
        pytest.param("a\x7fb", id="delete"),
        pytest.param("a\u2028b", id="line-separator"),
        pytest.param("a\u2029b", id="paragraph-separator"),
        pytest.param("a\u2060b", id="word-joiner"),
        pytest.param("a\ufeffb", id="byte-order-mark"),
        pytest.param("a\u202ab", id="left-to-right-embedding"),
        pytest.param("a\u2066b", id="left-to-right-isolate"),
        pytest.param("a\u2069b", id="pop-directional-isolate"),
        pytest.param("a\u00adb", id="soft-hyphen"),
        pytest.param("a\u061cb", id="arabic-letter-mark"),
        pytest.param("a\u206ab", id="deprecated-format-character"),
        pytest.param("a\U000e0041b", id="tag-character"),
        pytest.param("a\ufff9b", id="interlinear-annotation"),
        pytest.param("a\u2065b", id="unassigned-ignorable"),
        pytest.param("a\u3164b", id="hangul-filler"),
        pytest.param("a\u2800b", id="blank-braille"),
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
        pytest.param("résumé-été.txt", id="accented"),
        pytest.param("报告.txt", id="cjk"),
        pytest.param("می\u200cخواهم.txt", id="persian-zero-width-non-joiner"),
        pytest.param("\U0001f468\u200d\U0001f469\u200d\U0001f467.txt", id="family-emoji-joiners"),
        pytest.param("e\u0301.txt", id="combining-mark"),
        pytest.param("\u05d0\u200f1.txt", id="right-to-left-mark"),
        pytest.param("\u05d0\u200e1.txt", id="left-to-right-mark"),
        pytest.param("\u2764\ufe0f.txt", id="emoji-variation-selector"),
    ],
)
def test_validate_new_name_accepted(name: str) -> None:
    """Req 6: valid file names are returned unchanged."""
    assert validate_new_name(name) == name


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param({"st_mode": stat.S_IFREG | 0o644}, False, id="regular"),
        pytest.param({"st_mode": stat.S_IFDIR | 0o755}, False, id="folder"),
        pytest.param({"st_mode": stat.S_IFLNK | 0o777}, True, id="symlink"),
        pytest.param({"st_mode": stat.S_IFDIR, "st_reparse_tag": 0xA0000003}, True, id="junction"),
        pytest.param(
            {"st_mode": stat.S_IFREG, "st_reparse_tag": 0xA000000C}, True, id="win-symlink"
        ),
        pytest.param({"st_mode": stat.S_IFREG, "st_reparse_tag": 0x9000001A}, False, id="onedrive"),
    ],
)
def test_is_link_stat(fields: dict[str, int], expected: bool) -> None:
    """is_link_stat flags symlinks and junctions, and ignores other reparse points."""
    assert is_link_stat(SimpleNamespace(**fields)) is expected  # type: ignore[arg-type]


def test_paths_equal_follows_the_os_case_rule() -> None:
    """Paths differing only by case are equal on Windows and different elsewhere."""
    upper, lower = Path("/Data/File.txt"), Path("/data/file.txt")

    assert paths_equal(upper, upper)
    assert paths_equal(upper, lower) is (sys.platform == "win32")
    assert not paths_equal(upper, Path("/data/other.txt"))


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
