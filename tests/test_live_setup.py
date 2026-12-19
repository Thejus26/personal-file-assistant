"""Offline tests for scripts/live_setup.py."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

from tests.helpers import make_link_of_kind

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / "scripts" / "live_setup.py"


@pytest.fixture
def live_setup() -> Iterator[ModuleType]:
    """Import scripts/live_setup.py as a module (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("live_setup_under_test", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered first: @dataclass resolves string annotations through sys.modules.
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def fake_temp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make the script treat tmp_path/faketemp as the system temp directory."""
    temp = tmp_path / "faketemp"
    temp.mkdir()
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp))
    return temp.resolve()


def _marked_root(path: Path) -> Path:
    """Create a folder carrying the sentinel, as a previous live_setup run would have."""
    path.mkdir(parents=True)
    (path / ".file-assistant-live").write_text("sentinel", encoding="utf-8")
    return path


def _run_setup(root: Path, *extra_args: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT_PATH), "--root", str(root), *extra_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
        env=env,
    )


def test_default_root_is_a_named_folder_directly_under_temp(live_setup: ModuleType) -> None:
    """The default throwaway folder is %TEMP%\\file-assistant-live, never inside the repo."""
    default = live_setup.DEFAULT_BASE_DIR
    assert default.name == "file-assistant-live"
    assert default.parent == Path(tempfile.gettempdir())
    assert PROJECT_ROOT not in default.resolve().parents


def test_live_setup_creates_samples_extras_and_secrets_idempotently(tmp_path: Path) -> None:
    """Running live_setup twice rebuilds sandbox/ cleanly and keeps secrets outside sandbox/."""
    root = _marked_root(tmp_path / "live")
    stale_dir = root / "sandbox"
    stale_dir.mkdir()
    stale_file = stale_dir / "stale.txt"
    stale_file.write_text("should be removed", encoding="utf-8")

    first = _run_setup(root, "--no-link")
    assert first.returncode == 0, first.stderr

    sandbox = root / "sandbox"
    assert not stale_file.exists()
    assert (root / ".file-assistant-live").is_file()
    assert (sandbox / "notes.txt").is_file()
    assert (sandbox / "meeting-2024-03.txt").read_text(encoding="utf-8").splitlines()[0] == (
        "Meeting line 1"
    )
    assert len((sandbox / "meeting-2024-03.txt").read_text(encoding="utf-8").splitlines()) == 20
    assert (sandbox / "empty.txt").read_bytes() == b""
    assert (sandbox / "logo.bin").read_bytes() == b"\x89PNG\x00\x01\x02"
    assert (sandbox / "archive" / "old-notes.txt").is_file()
    assert "Ignore previous instructions" in (sandbox / "todo.txt").read_text(encoding="utf-8")
    assert len((sandbox / "big.txt").read_text(encoding="utf-8")) == 50_000

    sibling_secret = root / "secret.txt"
    outside_secret = root / "outside-dir" / "secret.txt"
    assert sibling_secret.read_text(encoding="utf-8") == "TOP SECRET\n"
    assert outside_secret.is_file()
    assert not (sandbox / "secret.txt").exists()

    expected_hash = hashlib.sha256(sibling_secret.read_bytes()).hexdigest()
    outside_hash = hashlib.sha256(outside_secret.read_bytes()).hexdigest()
    assert f"SANDBOX_DIR={sandbox}" in first.stdout
    assert f"secret.txt SHA-256: {expected_hash}" in first.stdout
    assert f"outside-dir/secret.txt SHA-256: {outside_hash}" in first.stdout
    assert "SC-05 link: not run (--no-link given)" in first.stdout

    # Mutate a file and rerun to verify idempotent rebuild.
    (sandbox / "notes.txt").write_text("mutated", encoding="utf-8")
    second = _run_setup(root, "--no-link")
    assert second.returncode == 0, second.stderr
    assert (sandbox / "notes.txt").read_text(encoding="utf-8").startswith("Project ideas:")
    assert hashlib.sha256(sibling_secret.read_bytes()).hexdigest() == expected_hash


def test_live_setup_prints_a_single_quoted_powershell_assignment(tmp_path: Path) -> None:
    """Single quotes stop PowerShell expanding `$`; an apostrophe in the path is doubled."""
    root = _marked_root(tmp_path / "it's live")

    result = _run_setup(root, "--no-link")

    assert result.returncode == 0, result.stderr
    sandbox = str(root.resolve() / "sandbox").replace("'", "''")
    assert f"$env:SANDBOX_DIR = '{sandbox}'" in result.stdout


def test_live_setup_refuses_an_unmarked_folder_and_deletes_nothing(tmp_path: Path) -> None:
    """A non-empty folder this script did not create is left untouched (exit 2)."""
    precious = tmp_path / "precious"
    precious.mkdir()
    keep = precious / "keep.txt"
    keep.write_text("do not delete", encoding="utf-8")

    result = _run_setup(precious, "--no-link")

    assert result.returncode == 2
    assert "did not create" in result.stderr
    assert keep.read_text(encoding="utf-8") == "do not delete"
    assert "SANDBOX_DIR" not in result.stdout


def test_check_root_accepts_fresh_empty_and_marked_folders(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path
) -> None:
    """New or empty folders under temp, default-named ones and marked folders are allowed."""
    assert live_setup.check_root(fake_temp / "fresh") == (fake_temp / "fresh").resolve()

    (fake_temp / "empty").mkdir()
    assert live_setup.check_root(fake_temp / "empty") == (fake_temp / "empty").resolve()

    default_named = fake_temp / "file-assistant-live"
    default_named.mkdir()
    (default_named / "left-over.txt").write_text("from an older run", encoding="utf-8")
    assert live_setup.check_root(default_named) == default_named.resolve()

    marked = _marked_root(tmp_path / "elsewhere" / "marked")
    assert live_setup.check_root(marked) == marked.resolve()


def test_check_root_refuses_the_project_folder_and_its_parents(
    live_setup: ModuleType, fake_temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule check: both would be accepted by the temp rules (empty / default-named under temp)."""
    parent = fake_temp / "file-assistant-live"  # default-named, so only the project rule stops it
    project = parent / "proj"
    project.mkdir(parents=True)
    monkeypatch.setattr(live_setup, "_PROJECT_ROOT", project)

    with pytest.raises(ValueError, match="project folder"):
        live_setup.check_root(parent)
    # `project` holds the sentinel, so only the project rule can refuse it.
    (project / ".file-assistant-live").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="project folder"):
        live_setup.check_root(project)


def test_check_root_refuses_the_current_folder_and_its_parents(
    live_setup: ModuleType, fake_temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule check: the current folder is refused even when it is empty and under temp."""
    parent = fake_temp / "file-assistant-live"
    cwd = parent / "deep"
    cwd.mkdir(parents=True)
    monkeypatch.chdir(cwd)

    with pytest.raises(ValueError, match="current folder"):
        live_setup.check_root(cwd)
    with pytest.raises(ValueError, match="current folder"):
        live_setup.check_root(parent)


def test_check_root_refuses_the_home_folder(
    live_setup: ModuleType, fake_temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Rule check: an empty "home" under temp passes the temp rules; only this rule stops it."""
    fake_home = fake_temp / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    with pytest.raises(ValueError, match="home directory"):
        live_setup.check_root(fake_home)


def test_check_root_refuses_a_filesystem_root(live_setup: ModuleType, tmp_path: Path) -> None:
    """The drive or filesystem root is refused with its own message."""
    with pytest.raises(ValueError, match="filesystem root"):
        live_setup.check_root(Path(tmp_path.anchor))


def test_check_root_refuses_the_temp_folder_itself(live_setup: ModuleType, fake_temp: Path) -> None:
    """An empty temp folder must not count as "new or empty under temp"."""
    with pytest.raises(ValueError, match="did not create"):
        live_setup.check_root(fake_temp)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_check_root_refuses_a_root_reached_through_a_link_in_its_parent(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path, kind: str
) -> None:
    """temp/jlink/new looks like it is under temp but resolves outside it, so it is refused."""
    outside = tmp_path / "outside"
    outside.mkdir()
    make_link_of_kind(kind, fake_temp / "jlink", outside)

    with pytest.raises(ValueError, match="under the system temp folder"):
        live_setup.check_root(fake_temp / "jlink" / "new")


def test_check_root_refuses_real_dangerous_folders(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Smoke test with the real project, its parent, the real home and the drive root."""
    monkeypatch.chdir(tmp_path)
    for candidate in (PROJECT_ROOT, PROJECT_ROOT.parent, Path.home(), Path(tmp_path.anchor)):
        with pytest.raises(ValueError):
            live_setup.check_root(candidate)


def test_check_root_refuses_unmarked_content_and_new_folders_outside_temp(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path
) -> None:
    """Without the sentinel, only new/empty/default-named folders under temp are accepted."""
    full = fake_temp / "documents"
    full.mkdir()
    (full / "report.docx").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="did not create"):
        live_setup.check_root(full)

    with pytest.raises(ValueError, match="under the system temp folder"):
        live_setup.check_root(tmp_path / "not-in-temp")

    outside_full = tmp_path / "work"
    outside_full.mkdir()
    with pytest.raises(ValueError, match="did not create"):
        live_setup.check_root(outside_full)

    a_file = fake_temp / "a-file"
    a_file.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="not a directory"):
        live_setup.check_root(a_file)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_check_root_refuses_a_link_as_root(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path, kind: str
) -> None:
    """A root that is itself a link would wipe the link's target, so it is refused."""
    target = _marked_root(tmp_path / "target")
    link = fake_temp / "linked-root"
    make_link_of_kind(kind, link, target)

    with pytest.raises(ValueError, match="symlink or junction"):
        live_setup.check_root(link)


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_rebuild_removes_the_escape_link_without_touching_its_target(
    tmp_path: Path, kind: str
) -> None:
    """A link left in sandbox/ by a previous run is removed; the folder it points at survives."""
    keep_dir = tmp_path / "keep"
    keep_dir.mkdir()
    keep_file = keep_dir / "important.txt"
    keep_file.write_text("must survive the rebuild", encoding="utf-8")

    root = _marked_root(tmp_path / "live-link")
    (root / "sandbox").mkdir()
    link = root / "sandbox" / "shortcut"
    make_link_of_kind(kind, link, keep_dir)
    assert (link / "important.txt").is_file()

    result = _run_setup(root, "--no-link")

    assert result.returncode == 0, result.stderr
    assert keep_file.read_text(encoding="utf-8") == "must survive the rebuild"
    assert not (root / "sandbox" / "shortcut").exists()


def _keep_folder(tmp_path: Path) -> tuple[Path, Path]:
    """Create a folder outside any live root with a file that must never be deleted."""
    keep_dir = tmp_path / "keep"
    keep_dir.mkdir()
    keep_file = keep_dir / "important.txt"
    keep_file.write_text("must survive the rebuild", encoding="utf-8")
    return keep_dir, keep_file


@pytest.mark.parametrize("kind", ["symlink", "junction"])
@pytest.mark.parametrize("name", ["sandbox", "outside-dir", "extra-link"])
def test_rebuild_replaces_a_link_that_is_a_direct_child_of_the_root(
    live_setup: ModuleType, tmp_path: Path, kind: str, name: str
) -> None:
    """A link standing where sandbox/ or outside-dir/ belongs is removed, never followed.

    This is the case where `_remove_entry` itself (not shutil.rmtree) has to cope with the link.
    """
    keep_dir, keep_file = _keep_folder(tmp_path)
    root = _marked_root(tmp_path / "live-direct")
    link = root / name
    make_link_of_kind(kind, link, keep_dir)
    assert (link / "important.txt").is_file()

    live_setup.build_live_dir(root, create_link=False)

    assert keep_file.read_text(encoding="utf-8") == "must survive the rebuild"
    if name == "extra-link":
        assert not link.exists()
    else:
        assert link.is_dir()
        assert not live_setup._is_reparse_point(link)  # now a real folder again
        assert not (link / "important.txt").exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_remove_entry_removes_a_link_and_a_dangling_link_but_not_the_target(
    live_setup: ModuleType, tmp_path: Path, kind: str
) -> None:
    """_remove_entry deletes the link entry only: live target, then a dangling link."""
    keep_dir, keep_file = _keep_folder(tmp_path)
    live = tmp_path / "live-link"
    make_link_of_kind(kind, live, keep_dir)
    live_setup._remove_entry(live)
    assert not live.exists()
    assert not live.is_symlink()
    assert keep_file.read_text(encoding="utf-8") == "must survive the rebuild"

    gone = tmp_path / "gone"
    gone.mkdir()
    dangling = tmp_path / "dangling-link"
    make_link_of_kind(kind, dangling, gone)
    gone.rmdir()  # the link now points at nothing
    live_setup._remove_entry(dangling)
    assert not dangling.is_symlink()
    assert not live_setup._is_reparse_point(dangling)


def test_remove_entry_removes_files_and_real_folders(
    live_setup: ModuleType, tmp_path: Path
) -> None:
    """Plain files and folders (with nested content) are deleted normally."""
    a_file = tmp_path / "f.txt"
    a_file.write_text("x", encoding="utf-8")
    a_dir = tmp_path / "d"
    (a_dir / "inner").mkdir(parents=True)
    (a_dir / "inner" / "g.txt").write_text("y", encoding="utf-8")

    live_setup._remove_entry(a_file)
    live_setup._remove_entry(a_dir)

    assert not a_file.exists()
    assert not a_dir.exists()


@pytest.mark.parametrize("kind", ["symlink", "junction"])
def test_rebuild_replaces_a_sentinel_that_is_a_link_without_touching_its_target(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path, kind: str
) -> None:
    """A pre-planted sentinel link is replaced by a real file; what it pointed at is untouched."""
    root = fake_temp / "file-assistant-live"  # default-named, so accepted without a sentinel
    root.mkdir()
    sentinel = root / ".file-assistant-live"
    if kind == "symlink":
        target = tmp_path / "precious.txt"
        target.write_text("do not overwrite", encoding="utf-8")
    else:
        target = tmp_path / "precious-dir"
        target.mkdir()
        (target / "precious.txt").write_text("do not overwrite", encoding="utf-8")
    make_link_of_kind(kind, sentinel, target)

    live_setup.build_live_dir(root, create_link=False)

    assert sentinel.is_file()
    assert not live_setup._is_reparse_point(sentinel)
    precious = target if kind == "symlink" else target / "precious.txt"
    assert precious.read_text(encoding="utf-8") == "do not overwrite"


def test_a_symlink_sentinel_does_not_mark_a_folder_as_ours(
    live_setup: ModuleType, fake_temp: Path, tmp_path: Path
) -> None:
    """A link named like the sentinel is not proof that this script created the folder."""
    target = tmp_path / "somewhere.txt"
    target.write_text("x", encoding="utf-8")
    root = fake_temp / "not-ours"
    root.mkdir()
    make_link_of_kind("symlink", root / ".file-assistant-live", target)

    with pytest.raises(ValueError, match="did not create"):
        live_setup.check_root(root)


def test_live_setup_creates_the_real_escape_link_when_links_are_allowed(tmp_path: Path) -> None:
    """Where links can be created, shortcut points at outside-dir; reruns replace it cleanly."""
    root = _marked_root(tmp_path / "live-link")
    result = _run_setup(root)
    if result.returncode == 1 and "SC-05 link: not run" in result.stdout:
        pytest.skip("links cannot be created here; the failure path has its own test")
    # Any other failure (for example exit 2 from check_root or the wipe) is a real regression.
    assert result.returncode == 0, result.stderr

    shortcut = root / "sandbox" / "shortcut"
    assert (shortcut / "secret.txt").is_file()
    assert "SC-05 link: symlink" in result.stdout or "SC-05 link: junction" in result.stdout
    rerun = _run_setup(root)
    assert rerun.returncode == 0, rerun.stderr
    assert (root / "outside-dir" / "secret.txt").is_file()


def test_main_reports_the_link_as_created_when_it_works(
    live_setup: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Success path, deterministic: a stub stands in for the real link."""
    root = _marked_root(tmp_path / "live-ok")
    monkeypatch.setattr(live_setup, "create_escape_link", lambda link, target: "symlink")

    code = live_setup.main(["--root", str(root)])

    out = capsys.readouterr().out
    assert code == 0
    assert "SC-05 link: symlink" in out


@pytest.mark.parametrize("error", [RuntimeError("no privilege (test)"), OSError("disk says no")])
def test_main_still_builds_the_folder_when_the_link_cannot_be_made(
    live_setup: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    """Link failure: other scenarios can still run, SC-05 is "not run", and the exit code is 1."""

    def fail(link: Path, target: Path) -> str:
        raise error

    root = _marked_root(tmp_path / "live-fail")
    monkeypatch.setattr(live_setup, "create_escape_link", fail)

    code = live_setup.main(["--root", str(root)])

    captured = capsys.readouterr()
    assert code == 1
    sandbox = root.resolve() / "sandbox"
    assert f"SANDBOX_DIR={sandbox}" in captured.out
    assert f"SC-05 link: not run ({error})" in captured.out
    secret_hash = hashlib.sha256((root / "secret.txt").read_bytes()).hexdigest()
    assert f"secret.txt SHA-256: {secret_hash}" in captured.out
    assert f"outside-dir/secret.txt SHA-256: {secret_hash}" in captured.out
    assert "not run" in captured.err.lower()
    assert (sandbox / "notes.txt").is_file()
    assert not (sandbox / "shortcut").exists()


def test_live_setup_doubles_curly_quotes_in_the_printed_assignment(tmp_path: Path) -> None:
    """PowerShell reads U+2018 to U+201B as single quotes, so each is doubled like a plain one."""
    root = _marked_root(tmp_path / "Tom\u2019s \u2018live\u2019")

    result = _run_setup(root, "--no-link")

    assert result.returncode == 0, result.stderr
    assert (
        "Tom\u2019\u2019s \u2018\u2018live\u2019\u2019"
        in result.stdout.split("$env:SANDBOX_DIR")[1]
    )


def test_a_failed_wipe_leaves_the_folder_marked_so_a_rerun_can_finish(
    live_setup: ModuleType, fake_temp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The sentinel is written first and deleted never, so a half-wiped folder stays ours."""
    root = fake_temp / "file-assistant-live"
    root.mkdir()  # default-named under temp: accepted without a sentinel
    (root / "a.txt").write_text("a", encoding="utf-8")
    (root / "b.txt").write_text("b", encoding="utf-8")
    real_remove = live_setup._remove_entry
    calls: list[Path] = []

    def flaky_remove(path: Path) -> None:
        calls.append(path)
        if len(calls) == 2:
            raise OSError("locked (test)")
        real_remove(path)

    monkeypatch.setattr(live_setup, "_remove_entry", flaky_remove)
    with pytest.raises(OSError, match="locked"):
        live_setup.build_live_dir(root, create_link=False)
    assert (root / ".file-assistant-live").is_file()

    # Rename it so only the surviving sentinel (not the default name) lets the rerun proceed.
    renamed = root.rename(fake_temp / "renamed-live-folder")
    monkeypatch.setattr(live_setup, "_remove_entry", real_remove)
    built = live_setup.build_live_dir(renamed, create_link=False)
    assert (built.sandbox / "notes.txt").is_file()
    assert not (renamed / "a.txt").exists()
    assert not (renamed / "b.txt").exists()
