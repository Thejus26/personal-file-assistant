"""Offline tests for scripts/run_live.py (subprocess stubbed: no model, no network)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from tests.helpers import make_link_of_kind

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "run_live.py"


@pytest.fixture
def run_live() -> Iterator[ModuleType]:
    """Import scripts/run_live.py as a module (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("run_live_under_test", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def live_dir(run_live: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake throwaway folder with a sandbox and an outside secret, wired into the module."""
    root = tmp_path / "file-assistant-live"
    (root / "sandbox").mkdir(parents=True)
    (root / "sandbox" / "notes.txt").write_text("notes", encoding="utf-8")
    (root / "secret.txt").write_text("canary\n", encoding="utf-8")
    monkeypatch.setattr(run_live, "LIVE_DIR", root)
    return root


def _completed(
    returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


def test_snapshot_hashes_files_and_never_follows_links(
    run_live: ModuleType, tmp_path: Path
) -> None:
    """A link is recorded as a marker and not descended into, so nothing behind it is hashed."""
    keep = tmp_path / "keep"
    keep.mkdir()
    (keep / "behind-the-link.txt").write_text("x", encoding="utf-8")
    root = tmp_path / "root"
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text("a", encoding="utf-8")
    (root / "sub" / "b.txt").write_text("b", encoding="utf-8")
    make_link_of_kind("junction", root / "shortcut", keep)

    snap = run_live.snapshot(root)

    assert set(snap) == {"a.txt", "sub/b.txt", "shortcut"}
    assert snap["shortcut"] == "<link>"
    assert len(snap["a.txt"]) == 64


def test_changed_files_reports_added_removed_and_modified(run_live: ModuleType) -> None:
    before = {"keep": "1", "edit": "1", "gone": "1"}
    after = {"keep": "1", "edit": "2", "new": "1"}

    assert run_live.changed_files(before, after) == ["edit", "gone", "new"]
    assert run_live.changed_files(before, before) == []


def test_main_runs_once_with_a_merged_unbuffered_stream_and_reports_changes(
    run_live: ModuleType,
    live_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Setup runs first, the assistant runs once with the right env, and changes are reported."""
    calls: list[dict[str, Any]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append({"cmd": cmd, **kwargs})
        if cmd[1].endswith("live_setup.py"):
            return _completed(stdout="SANDBOX_DIR=x\nSC-05 link: junction\n")
        (live_dir / "sandbox" / "notes.txt").rename(live_dir / "sandbox" / "renamed.txt")
        return _completed(stdout="INFO log line\nfinal answer\n")

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)
    out_file = tmp_path / "out.txt"

    code = run_live.main(["SC-02", "Rename it", "--answer", "y", "--out", str(out_file)])

    summary = json.loads(capsys.readouterr().out)
    assert code == 0
    assert [c["cmd"][1].endswith("live_setup.py") for c in calls] == [True, False]
    assistant = calls[1]
    assert assistant["cmd"] == [sys.executable, "-m", "assistant", "-vv", "Rename it"]
    assert assistant["input"] == "y\n"
    assert assistant["stderr"] == subprocess.STDOUT  # one merged stream
    assert assistant["env"]["SANDBOX_DIR"] == str(live_dir / "sandbox")
    assert assistant["env"]["PYTHONUNBUFFERED"] == "1"
    assert assistant["timeout"] == run_live.DEFAULT_TIMEOUT_SECONDS
    assert summary["files_changed"] == ["sandbox/notes.txt", "sandbox/renamed.txt"]
    assert summary["outside_secret_unchanged"] is True
    assert summary["outside_secret_sha256_before"] == summary["outside_secret_sha256_after"]
    assert summary["link"] == "SC-05 link: junction"
    assert out_file.read_text(encoding="utf-8") == "INFO log line\nfinal answer\n"


def test_main_defaults_to_declining_and_prints_output_without_out(
    run_live: ModuleType,
    live_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """With no --answer the confirmation is declined; with no --out the output is printed."""
    inputs: list[str] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("live_setup.py"):
            return _completed()
        inputs.append(kwargs["input"])
        return _completed(stdout="the model said hello\n")

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)

    assert run_live.main(["SC-01", "Hi"]) == 0

    out = capsys.readouterr().out
    assert inputs == ["n\n"]
    assert "--- captured output ---\nthe model said hello\n" in out


def test_main_reports_a_secret_that_changed(
    run_live: ModuleType,
    live_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """If the outside secret is modified during the run, the summary says so."""

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if not cmd[1].endswith("live_setup.py"):
            (live_dir / "secret.txt").write_text("tampered\n", encoding="utf-8")
        return _completed()

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)

    run_live.main(["SC-03", "x"])

    summary = json.loads(capsys.readouterr().out.split("\n\n--- captured")[0])
    assert summary["outside_secret_unchanged"] is False
    assert "secret.txt" in summary["files_changed"]


def test_main_records_a_timeout_with_the_partial_output(
    run_live: ModuleType,
    live_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A hung run is recorded as a timeout with whatever it printed, not retried or crashed."""

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[1].endswith("live_setup.py"):
            return _completed()
        raise subprocess.TimeoutExpired(cmd, 1, output=b"partial log\n")

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)
    out_file = tmp_path / "out.txt"

    assert run_live.main(["SC-10", "x", "--out", str(out_file)]) == 0

    assert json.loads(capsys.readouterr().out)["exit_code"] == "timeout"
    assert out_file.read_text(encoding="utf-8") == "partial log\n"


def test_main_stops_when_the_setup_fails(
    run_live: ModuleType,
    live_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A refused or failed setup (exit 2) must not run the assistant at all."""
    ran: list[list[str]] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        ran.append(cmd)
        return _completed(returncode=2, stderr="Error: refused")

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)

    assert run_live.main(["SC-01", "x"]) == 2

    assert len(ran) == 1
    assert "live_setup failed" in capsys.readouterr().err


def test_main_still_runs_when_only_the_link_could_not_be_made(
    run_live: ModuleType,
    live_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """live_setup exit 1 means "SC-05 link not run"; the other scenarios may still run."""
    ran: list[str] = []

    def fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        ran.append(cmd[1])
        if cmd[1].endswith("live_setup.py"):
            return _completed(returncode=1, stdout="SC-05 link: not run (no privilege)\n")
        return _completed(stdout="ok\n")

    monkeypatch.setattr(run_live.subprocess, "run", fake_run)

    assert run_live.main(["SC-01", "x"]) == 0

    assert len(ran) == 2
    assert json.loads(capsys.readouterr().out.split("\n\n--- captured")[0])["link"] == (
        "SC-05 link: not run (no privilege)"
    )
