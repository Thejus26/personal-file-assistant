"""Tests for the ``rename_file`` tool."""

from __future__ import annotations

import ast
import logging
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from assistant.errors import SandboxError, ToolError, ToolExecutionError
from assistant.tools.rename_file import build_rename_file_tool
from tests.conftest import Sandbox
from tests.helpers import make_link, make_link_of_kind

_MODULE = Path(__file__).resolve().parents[1] / "src" / "assistant" / "tools" / "rename_file.py"


def _names(folder: Path) -> list[str]:
    """Return the sorted entry names actually on disk (not what a case-blind lookup finds)."""
    return sorted(p.name for p in folder.iterdir())


def test_rename_file_normal(sandbox: Sandbox, caplog: pytest.LogCaptureFixture) -> None:
    """Normal rename: old name gone, new name has the same bytes, nothing else changes."""
    before = sandbox.snapshot()

    _, handler = build_rename_file_tool(sandbox.root)
    with caplog.at_level(logging.INFO):
        result = handler({"path": "notes.txt", "new_name": "notes-summary.txt"})

    assert result == "Renamed 'notes.txt' to 'notes-summary.txt'."
    assert "notes.txt" not in _names(sandbox.root)
    after = sandbox.snapshot()
    expected = dict(before)
    expected["sandbox/notes-summary.txt"] = expected.pop("sandbox/notes.txt")
    assert after == expected
    records = [r for r in caplog.records if r.name.endswith("rename_file")]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].getMessage() == "rename old='notes.txt' new='notes-summary.txt'"
    assert "notes.txt" in records[0].getMessage()
    assert "notes-summary.txt" in records[0].getMessage()


def test_rename_file_case_only_allowed(sandbox: Sandbox) -> None:
    """A case-only rename really changes the name on disk, on every OS."""
    expected_bytes = (sandbox.root / "notes.txt").read_bytes()
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    result = handler({"path": "notes.txt", "new_name": "Notes.txt"})

    assert result == "Renamed 'notes.txt' to 'Notes.txt'."
    names = _names(sandbox.root)
    assert "Notes.txt" in names
    assert "notes.txt" not in names
    assert (sandbox.root / "Notes.txt").read_bytes() == expected_bytes
    assert seen == [("notes.txt", "Notes.txt")]


def test_rename_file_same_name_refused(sandbox: Sandbox) -> None:
    """Renaming to the exact same name raises ToolExecutionError."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="same as the current name"):
        handler({"path": "notes.txt", "new_name": "notes.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_clash_exact_and_case_insensitive(sandbox: Sandbox) -> None:
    """Clash with an existing file (exact or differing only by case) is refused."""
    existing = sandbox.root / "NOTES-OLD.TXT"
    existing.write_bytes(b"keep-me")
    existing_bytes = existing.read_bytes()
    before = sandbox.snapshot()

    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="already exists"):
        handler({"path": "notes.txt", "new_name": "empty.txt"})
    sandbox.assert_unchanged(before)

    with pytest.raises(ToolExecutionError, match="already exists"):
        handler({"path": "notes.txt", "new_name": "Notes-old.txt"})
    assert existing.read_bytes() == existing_bytes
    sandbox.assert_unchanged(before)


def test_rename_file_clash_with_folder_refused(sandbox: Sandbox) -> None:
    """A folder with the target name counts as a clash."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="already exists"):
        handler({"path": "notes.txt", "new_name": "ARCHIVE"})

    sandbox.assert_unchanged(before)


def test_rename_file_same_name_in_other_folder_allowed(sandbox: Sandbox) -> None:
    """A clash is per folder: the same name in a different folder is fine."""
    (sandbox.root / "archive" / "notes.txt").write_bytes(b"other")
    _, handler = build_rename_file_tool(sandbox.root)

    result = handler({"path": "archive/notes.txt", "new_name": "empty.txt"})

    assert result == "Renamed 'archive/notes.txt' to 'empty.txt'."
    assert (sandbox.root / "archive" / "empty.txt").read_bytes() == b"other"
    assert (sandbox.root / "empty.txt").read_bytes() == b""


def test_rename_file_missing_and_folder_source(sandbox: Sandbox) -> None:
    """A missing source or a folder source is refused."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="not found"):
        handler({"path": "missing.txt", "new_name": "x.txt"})
    sandbox.assert_unchanged(before)

    with pytest.raises(ToolExecutionError, match="not a regular file"):
        handler({"path": "archive", "new_name": "archive2"})
    sandbox.assert_unchanged(before)

    with pytest.raises(ToolExecutionError, match="not a regular file"):
        handler({"path": ".", "new_name": "x"})
    sandbox.assert_unchanged(before)


def test_rename_file_symlink_to_file_refused(sandbox: Sandbox) -> None:
    """A symlink source is refused, and its target keeps its name."""
    make_link(sandbox.root / "link.txt", sandbox.root / "notes.txt")
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="'link.txt' is not a regular file"):
        handler({"path": "link.txt", "new_name": "x.txt"})

    sandbox.assert_unchanged(before)
    assert "notes.txt" in _names(sandbox.root)


def test_rename_file_symlink_to_outside_refused(sandbox: Sandbox) -> None:
    """A symlink to the outside secret is refused and the secret is untouched."""
    make_link(sandbox.root / "leak.txt", sandbox.secret)
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError, match="outside the sandbox"):
        handler({"path": "leak.txt", "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
@pytest.mark.parametrize("path", ["leak/data.txt", "leak"])
def test_rename_file_link_to_outside_folder_refused(sandbox: Sandbox, kind: str, path: str) -> None:
    """A link to a folder outside the sandbox is refused, as the source or as a folder of it."""
    # A separate folder, not the sandbox's parent: a link to the parent would loop through the
    # sandbox again and never end when the snapshot helper walks the tree.
    elsewhere = sandbox.root.parent / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "data.txt").write_bytes(b"outside")
    make_link_of_kind(kind, sandbox.root / "leak", elsewhere)
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError, match="outside the sandbox"):
        handler({"path": path, "new_name": "x.txt"})

    sandbox.assert_unchanged(before)
    assert (elsewhere / "data.txt").read_bytes() == b"outside"


def test_rename_file_dangling_symlink_refused(sandbox: Sandbox) -> None:
    """A symlink whose target does not exist is refused."""
    make_link(sandbox.root / "dangling.txt", sandbox.root / "no-such-file.txt")
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="'dangling.txt' is not a regular file"):
        handler({"path": "dangling.txt", "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_junction_as_source_refused(sandbox: Sandbox) -> None:
    """A junction to a folder is not a regular file."""
    make_link(sandbox.root / "alias", sandbox.root / "archive", junction=True)
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="not a regular file"):
        handler({"path": "alias", "new_name": "x"})

    sandbox.assert_unchanged(before)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("alias/old.txt", id="plain"),
        pytest.param("./alias/old.txt", id="dot-prefix"),
        pytest.param("alias//old.txt", id="double-slash"),
        pytest.param("alias\\old.txt", id="backslash"),
        pytest.param("alias/../alias/old.txt", id="dotdot-detour"),
        pytest.param(
            "ALIAS/old.txt",
            id="other-case",
            marks=pytest.mark.skipif(
                sys.platform != "win32", reason="needs a case-insensitive file system"
            ),
        ),
    ],
)
def test_rename_file_file_reached_through_link_refused(
    sandbox: Sandbox, kind: str, path: str
) -> None:
    """A file reached through a linked folder is refused: the path as written has a link in it."""
    (sandbox.root / "archive" / "old.txt").write_bytes(b"inner")
    make_link_of_kind(kind, sandbox.root / "alias", sandbox.root / "archive")
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="reached through a link"):
        handler({"path": path, "new_name": "x.txt"})

    sandbox.assert_unchanged(before)
    assert (sandbox.root / "archive" / "old.txt").read_bytes() == b"inner"


@pytest.mark.parametrize("kind", ["symlink", "junction"])
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("../sandbox/alias/old.txt", id="through-link"),
        pytest.param("..\\sandbox\\alias\\old.txt", id="through-link-backslash"),
        pytest.param("archive/../../sandbox/alias/old.txt", id="after-pop"),
        pytest.param("../sandbox/notes.txt", id="plain-file"),
    ],
)
def test_rename_file_leading_dotdot_refused(sandbox: Sandbox, kind: str, path: str) -> None:
    """A path that leaves the sandbox and comes back is refused, so it cannot hide a link."""
    (sandbox.root / "archive" / "old.txt").write_bytes(b"inner")
    make_link_of_kind(kind, sandbox.root / "alias", sandbox.root / "archive")
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError, match=r"outside the sandbox|must not start with"):
        handler({"path": path, "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(
            {"st_mode": stat.S_IFREG | 0o644, "st_reparse_tag": 0xA000000C},
            id="reparse-symlink-tag",
        ),
        pytest.param(
            {"st_mode": stat.S_IFREG | 0o644, "st_reparse_tag": 0xA0000003},
            id="reparse-junction-tag",
        ),
    ],
)
def test_rename_file_link_detected_from_stat(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch, fields: dict[str, int]
) -> None:
    """A source whose lstat says link is refused. Runs without symlink rights."""
    before = sandbox.snapshot()
    real_lstat = Path.lstat

    def fake_lstat(self: Path) -> object:
        if self.name == "notes.txt":
            return SimpleNamespace(**fields)
        return real_lstat(self)

    _, handler = build_rename_file_tool(sandbox.root)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", fake_lstat)
        with pytest.raises(ToolExecutionError, match="'notes.txt' is not a regular file"):
            handler({"path": "notes.txt", "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_unrelated_reparse_tag_not_treated_as_link(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reparse tag that is not a symlink or junction (for example OneDrive) is not refused."""
    real_lstat = Path.lstat

    def fake_lstat(self: Path) -> object:
        result = real_lstat(self)
        if self.name == "notes.txt":
            return SimpleNamespace(st_mode=result.st_mode, st_reparse_tag=0x9000001A)
        return result

    _, handler = build_rename_file_tool(sandbox.root)
    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", fake_lstat)
        result = handler({"path": "notes.txt", "new_name": "x.txt"})

    assert result == "Renamed 'notes.txt' to 'x.txt'."


@pytest.mark.parametrize(
    "bad_name",
    [
        pytest.param("a/b", id="forward-slash"),
        pytest.param("a\\b", id="backslash"),
        pytest.param("../outside.txt", id="traversal"),
        pytest.param("..", id="dotdot"),
        pytest.param(".", id="dot"),
        pytest.param("", id="empty"),
        pytest.param("CON", id="reserved"),
        pytest.param("CON.txt", id="reserved-with-extension"),
        pytest.param("NUL .txt", id="reserved-with-space"),
        pytest.param("trailing.", id="trailing-dot"),
        pytest.param("trailing ", id="trailing-space"),
        pytest.param("a.txt:stream", id="stream"),
        pytest.param("a.txt::$DATA", id="stream-data"),
        pytest.param("a<b", id="less-than"),
        pytest.param("a>b", id="greater-than"),
        pytest.param('a"b', id="quote"),
        pytest.param("a|b", id="pipe"),
        pytest.param("a?b", id="question"),
        pytest.param("a*b", id="star"),
        pytest.param("a" * 256, id="too-long"),
        pytest.param("a\x00b", id="nul"),
        pytest.param("a\nb", id="newline"),
        pytest.param("invoice\u202egpj.exe", id="right-to-left-override"),
        pytest.param("a\u200bb", id="zero-width-space"),
        pytest.param("a\u0085b", id="next-line"),
        pytest.param("a\u009bb", id="csi"),
        pytest.param("a\x7fb", id="delete"),
        pytest.param("a\u2028b", id="line-separator"),
    ],
)
def test_rename_file_bad_new_name_refused(sandbox: Sandbox, bad_name: str) -> None:
    """Invalid new_name values raise SandboxError without touching the filesystem."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError):
        handler({"path": "notes.txt", "new_name": bad_name})

    sandbox.assert_unchanged(before)


@pytest.mark.parametrize(
    "bad_path",
    ["../secret.txt", "archive/../../secret.txt", "..\\secret.txt", "../sandbox/../secret.txt"],
)
def test_rename_file_escaping_path_refused(sandbox: Sandbox, bad_path: str) -> None:
    """Paths escaping the sandbox raise SandboxError."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError):
        handler({"path": bad_path, "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_absolute_path_refused(sandbox: Sandbox) -> None:
    """Absolute paths raise SandboxError."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(SandboxError):
        handler({"path": str(sandbox.root / "notes.txt"), "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_confirm_declined(sandbox: Sandbox) -> None:
    """When confirm returns False, return declined observation and leave files unchanged."""
    before = sandbox.snapshot()
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return False

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    result = handler({"path": "notes.txt", "new_name": "x.txt"})

    assert result == "The user declined to rename 'notes.txt' to 'x.txt'. Nothing was changed."
    assert seen == [("notes.txt", "x.txt")]
    sandbox.assert_unchanged(before)


def test_rename_file_confirm_accepted_called_once(sandbox: Sandbox) -> None:
    """When confirm returns True it is called exactly once and the rename happens."""
    calls: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        calls.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    result = handler({"path": "notes.txt", "new_name": "x.txt"})

    assert result == "Renamed 'notes.txt' to 'x.txt'."
    assert calls == [("notes.txt", "x.txt")]
    assert "x.txt" in _names(sandbox.root)


@pytest.mark.parametrize(
    ("path", "new_name", "error"),
    [
        pytest.param("missing.txt", "x.txt", ToolExecutionError, id="missing"),
        pytest.param("archive", "x", ToolExecutionError, id="folder"),
        pytest.param("notes.txt", "notes.txt", ToolExecutionError, id="same-name"),
        pytest.param("notes.txt", "empty.txt", ToolExecutionError, id="clash"),
        pytest.param("notes.txt", "EMPTY.TXT", ToolExecutionError, id="case-clash"),
        pytest.param("notes.txt", "a/b", SandboxError, id="bad-name"),
        pytest.param("notes.txt", "CON", SandboxError, id="reserved-name"),
        pytest.param("../secret.txt", "x.txt", SandboxError, id="escape"),
    ],
)
def test_rename_file_confirm_not_called_after_failed_check(
    sandbox: Sandbox, path: str, new_name: str, error: type[ToolError]
) -> None:
    """The callback is never reached when an earlier check fails."""
    before = sandbox.snapshot()
    calls: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        calls.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(error):
        handler({"path": path, "new_name": new_name})

    assert calls == []
    sandbox.assert_unchanged(before)


def test_rename_file_confirm_not_called_for_link_source(sandbox: Sandbox) -> None:
    """The callback is not reached for a link source either."""
    make_link(sandbox.root / "link.txt", sandbox.root / "notes.txt")
    before = sandbox.snapshot()
    calls: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        calls.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(ToolExecutionError):
        handler({"path": "link.txt", "new_name": "x.txt"})

    assert calls == []
    sandbox.assert_unchanged(before)


def test_rename_file_confirm_receives_nested_display_paths(sandbox: Sandbox) -> None:
    """Confirm callback receives forward-slash display paths for nested files."""
    nested = sandbox.root / "archive" / "old.txt"
    nested.write_text("hi", encoding="utf-8")
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    result = handler({"path": "archive/old.txt", "new_name": "new.txt"})

    assert result == "Renamed 'archive/old.txt' to 'new.txt'."
    assert seen == [("archive/old.txt", "archive/new.txt")]


def test_rename_file_prompt_escapes_hidden_characters_of_existing_name(sandbox: Sandbox) -> None:
    """A right-to-left override in an on-disk name is shown as an escape, not applied or hidden."""
    hostile = sandbox.root / "invoice\u202egpj.exe"
    try:
        hostile.write_bytes(b"x")
    except OSError:
        pytest.skip("this OS refuses that file name")
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return False

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    result = handler({"path": "invoice\u202egpj.exe", "new_name": "plain.txt"})

    assert seen == [("invoice\\u202egpj.exe", "plain.txt")]
    assert result == (
        "The user declined to rename 'invoice\\u202egpj.exe' to 'plain.txt'. Nothing was changed."
    )


def test_rename_file_prompt_shows_zero_width_difference(sandbox: Sandbox) -> None:
    """Old and new names that differ only by a zero-width joiner look different in the prompt."""
    (sandbox.root / "report\u200d.txt").write_bytes(b"x")
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return False

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    handler({"path": "report\u200d.txt", "new_name": "report.txt"})

    assert seen == [("report\\u200d.txt", "report.txt")]
    assert seen[0][0] != seen[0][1]


def test_rename_file_new_name_with_zero_width_joiner_shown_escaped(sandbox: Sandbox) -> None:
    """An allowed joiner in the new name is visible in the prompt and in the observation."""
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    result = handler({"path": "notes.txt", "new_name": "می\u200cخواهم.txt"})

    assert seen == [("notes.txt", "می\\u200cخواهم.txt")]
    assert result == "Renamed 'notes.txt' to 'می\\u200cخواهم.txt'."
    assert "می\u200cخواهم.txt" in _names(sandbox.root)


def test_rename_file_quote_in_name_cannot_break_prompt_framing(sandbox: Sandbox) -> None:
    """A quote in a file name is escaped, so a name cannot imitate the 'old' to 'new' text."""
    (sandbox.root / "a' to 'b.txt").write_bytes(b"x")
    seen: list[tuple[str, str]] = []

    def confirm(old_d: str, new_d: str) -> bool:
        seen.append((old_d, new_d))
        return False

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)
    handler({"path": "a' to 'b.txt", "new_name": "c.txt"})

    assert seen == [("a\\' to \\'b.txt", "c.txt")]


def test_rename_file_error_messages_escape_names(sandbox: Sandbox) -> None:
    """Names echoed to the model in refusals are escaped as well."""
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError) as exc_info:
        handler({"path": "no\u202esuch.txt", "new_name": "x.txt"})

    assert str(exc_info.value) == "file 'no\\u202esuch.txt' not found"


def test_rename_file_source_replaced_by_folder_during_confirm_refused(sandbox: Sandbox) -> None:
    """If the source stops being a regular file while the user is asked, nothing is renamed."""
    source = sandbox.root / "notes.txt"

    def confirm(old_d: str, new_d: str) -> bool:
        source.unlink()
        source.mkdir()
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(ToolExecutionError, match="not a regular file"):
        handler({"path": "notes.txt", "new_name": "x.txt"})

    assert source.is_dir()
    assert "x.txt" not in _names(sandbox.root)


def test_rename_file_source_removed_during_confirm_refused(sandbox: Sandbox) -> None:
    """If the source disappears while the user is asked, the rename is refused."""
    source = sandbox.root / "notes.txt"

    def confirm(old_d: str, new_d: str) -> bool:
        source.unlink()
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(ToolExecutionError, match="not found"):
        handler({"path": "notes.txt", "new_name": "x.txt"})

    assert "x.txt" not in _names(sandbox.root)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_rename_file_source_folder_swapped_for_link_during_confirm_refused(
    sandbox: Sandbox, kind: str
) -> None:
    """A folder of the path swapped for a link while the user is asked is caught."""
    (sandbox.root / "archive" / "old.txt").write_bytes(b"inner")
    other = sandbox.root / "other"
    other.mkdir()
    (other / "old.txt").write_bytes(b"decoy")

    def confirm(old_d: str, new_d: str) -> bool:
        real = sandbox.root / "archive"
        real.rename(sandbox.root / "archive-moved")
        make_link_of_kind(kind, real, other)
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(ToolExecutionError, match="reached through a link"):
        handler({"path": "archive/old.txt", "new_name": "x.txt"})

    assert (other / "old.txt").read_bytes() == b"decoy"
    assert "x.txt" not in _names(other)


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("notes.txt", id="plain"),
        pytest.param("./notes.txt", id="dot-prefix"),
        pytest.param(".//notes.txt", id="double-slash"),
        pytest.param("archive/../notes.txt", id="dotdot-inside"),
        pytest.param("notes.txt/", id="trailing-slash"),
    ],
)
def test_rename_file_equivalent_path_forms_accepted(sandbox: Sandbox, path: str) -> None:
    """Ordinary spellings of the same path are not over-blocked."""
    _, handler = build_rename_file_tool(sandbox.root)

    result = handler({"path": path, "new_name": "x.txt"})

    assert result == "Renamed 'notes.txt' to 'x.txt'."
    assert "x.txt" in _names(sandbox.root)


@pytest.mark.skipif(sys.platform != "win32", reason="backslash is a separator only on Windows")
def test_rename_file_backslash_path_accepted_on_windows(sandbox: Sandbox) -> None:
    """A Windows-style separator in the path works for a nested file."""
    (sandbox.root / "archive" / "old.txt").write_bytes(b"inner")
    _, handler = build_rename_file_tool(sandbox.root)

    result = handler({"path": "archive\\old.txt", "new_name": "new.txt"})

    assert result == "Renamed 'archive/old.txt' to 'new.txt'."


def test_rename_file_not_a_directory_component_reports_not_found(sandbox: Sandbox) -> None:
    """A path that treats a file as a folder is reported as not found."""
    before = sandbox.snapshot()
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="not found"):
        handler({"path": "notes.txt/inner.txt", "new_name": "x.txt"})

    sandbox.assert_unchanged(before)


def test_rename_file_log_line_is_single_line_and_sanitised(
    sandbox: Sandbox, caplog: pytest.LogCaptureFixture
) -> None:
    """The INFO log line has no line separators or control characters from the names."""
    (sandbox.root / "a\u2028b\u202ec.txt").write_bytes(b"x")
    _, handler = build_rename_file_tool(sandbox.root)

    with caplog.at_level(logging.INFO):
        handler({"path": "a\u2028b\u202ec.txt", "new_name": "x.txt"})

    records = [r for r in caplog.records if r.name.endswith("rename_file")]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    message = records[0].getMessage()
    assert "a\u2028b" not in message
    assert "\u202e" not in message
    assert "a bc.txt" in message


def test_rename_file_target_created_during_confirm_is_not_overwritten(sandbox: Sandbox) -> None:
    """A file created while the user is being asked is caught by the second clash check."""
    created = sandbox.root / "late.txt"

    def confirm(old_d: str, new_d: str) -> bool:
        created.write_bytes(b"created-while-asking")
        return True

    _, handler = build_rename_file_tool(sandbox.root, confirm=confirm)

    with pytest.raises(ToolExecutionError, match="already exists"):
        handler({"path": "notes.txt", "new_name": "late.txt"})

    assert created.read_bytes() == b"created-while-asking"
    assert "notes.txt" in _names(sandbox.root)


@pytest.mark.parametrize(
    "failure",
    [PermissionError("locked"), FileExistsError("exists")],
    ids=["permission", "file-exists"],
)
def test_rename_file_oserror_chained(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch, failure: OSError
) -> None:
    """OSError from Path.rename becomes a path-free ToolExecutionError with the cause chained."""
    before = sandbox.snapshot()

    def boom(self: Path, target: Path) -> Path:
        raise failure

    monkeypatch.setattr(Path, "rename", boom)
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="could not rename 'notes.txt'") as exc_info:
        handler({"path": "notes.txt", "new_name": "x.txt"})

    assert exc_info.value.__cause__ is failure
    assert str(sandbox.root) not in str(exc_info.value)
    sandbox.assert_unchanged(before)


def test_rename_file_listing_failure_is_path_free(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure while listing the folder for the clash check does not leak the host path."""
    before = sandbox.snapshot()

    def boom(self: Path) -> list[Path]:
        raise OSError(f"cannot list {self}")

    monkeypatch.setattr(Path, "iterdir", boom)
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="could not rename 'notes.txt'") as exc_info:
        handler({"path": "notes.txt", "new_name": "x.txt"})

    assert exc_info.value.__cause__ is None
    assert exc_info.value.__context__ is None
    assert str(sandbox.root) not in str(exc_info.value)
    sandbox.assert_unchanged(before)


def test_rename_file_stat_failure_is_path_free(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A permission error on the source is reported as such, without the host path or context."""
    before = sandbox.snapshot()
    real_lstat = Path.lstat

    def fake_lstat(self: Path) -> object:
        if self.name == "notes.txt":
            raise PermissionError(f"denied {self}")
        return real_lstat(self)

    monkeypatch.setattr(Path, "lstat", fake_lstat)
    _, handler = build_rename_file_tool(sandbox.root)

    with pytest.raises(ToolExecutionError, match="permission denied") as exc_info:
        handler({"path": "notes.txt", "new_name": "x.txt"})

    assert exc_info.value.__context__ is None
    assert str(sandbox.root) not in str(exc_info.value)
    sandbox.assert_unchanged(before)


def test_rename_file_schema_shape(sandbox: Sandbox) -> None:
    """The schema is named rename_file with two required, bounded string parameters."""
    schema, _ = build_rename_file_tool(sandbox.root)

    assert schema.name == "rename_file"
    assert schema.parameters == {
        "type": "object",
        "properties": {
            "path": {"type": "string", "minLength": 1, "maxLength": 260},
            "new_name": {"type": "string", "minLength": 1, "maxLength": 255},
        },
        "required": ["path", "new_name"],
        "additionalProperties": False,
    }


def test_rename_file_module_uses_only_rename_to_change_files() -> None:
    """Static check: the module calls no delete, write, move or overwrite API, only one rename."""
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    attributes = [node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)]
    names = [node.id for node in ast.walk(tree) if isinstance(node, ast.Name)]
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    forbidden = {
        "remove",
        "removedirs",
        "renames",
        "unlink",
        "rmdir",
        "rmtree",
        "move",
        "replace",
        "copy",
        "copy2",
        "copyfile",
        "copytree",
        "link",
        "hardlink_to",
        "symlink_to",
        "utime",
        "chmod",
        "chown",
        "truncate",
        "write",
        "write_text",
        "write_bytes",
        "mkdir",
        "touch",
        "system",
        "popen",
        "open",
    }

    # An allowlist of imports: no os, shutil, subprocess or tempfile, so a bare ``remove(...)``
    # or ``move(...)`` cannot appear through ``from os import remove``.
    allowed_imports = {
        "__future__",
        "assistant",
        "collections",
        "logging",
        "pathlib",
        "re",
        "stat",
        "typing",
        "unicodedata",
    }
    assert imported <= allowed_imports
    assert forbidden.isdisjoint(attributes)
    assert forbidden.isdisjoint(names)
    assert attributes.count("rename") == 1
