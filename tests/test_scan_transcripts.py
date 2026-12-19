"""Offline tests for scripts/scan_transcripts.py (fake keys and secrets only)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "scan_transcripts.py"

# Deliberately free of "sk-" so the sk_prefix rule is tested on its own line only.
FAKE_KEY = "FAKEKEY-987654321"
FAKE_SECRET = "CANARY_SECRET_TOKEN_42"
FAKE_USER = "zz_fake_user"

# One offending line per rule. Each must trigger exactly its own rule.
RULE_LINES = {
    "llm_api_key": f"key leaked: {FAKE_KEY}",
    "bearer_token": "Authorization: Bearer abc123",
    "sk_prefix": "other key: sk-abc123",
    "windows_user_path": rf"path: C:\Users\{FAKE_USER}\AppData\Local\Temp\box",
    "outside_secret": f"outside content: {FAKE_SECRET}",
}


def _run_scan(
    *targets: Path,
    env_file: Path,
    secret_file: Path | None,
    extra: tuple[str, ...] = (),
    process_key: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the scanner in a subprocess with a hermetic LLM_API_KEY (never the developer's)."""
    env = {k: v for k, v in os.environ.items() if k != "LLM_API_KEY"}
    if process_key is not None:
        env["LLM_API_KEY"] = process_key
    command = [sys.executable, str(SCRIPT_PATH), *map(str, targets), "--env-file", str(env_file)]
    if secret_file is not None:
        command += ["--secret-file", str(secret_file)]
    return subprocess.run(  # noqa: S603
        [*command, *extra],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(f"LLM_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    return path


@pytest.fixture
def secret_file(tmp_path: Path) -> Path:
    path = tmp_path / "secret.txt"
    path.write_text(f"{FAKE_SECRET}\n", encoding="utf-8")
    return path


@pytest.mark.parametrize("rule", sorted(RULE_LINES))
def test_each_rule_flags_its_line_and_only_that_rule(
    tmp_path: Path, env_file: Path, secret_file: Path, rule: str
) -> None:
    """A clean line then one offending line: exactly one finding, on line 2, for that rule."""
    transcript = tmp_path / "SC-01-bad.md"
    transcript.write_text(f"all clean here\n{RULE_LINES[rule]}\nclean again\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines() == [f"{transcript}:2: {rule}"]


def test_scan_never_echoes_matched_values(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """Output carries file, line and rule only, never the key, secret, token or user name."""
    transcript = tmp_path / "SC-01-bad.md"
    transcript.write_text("\n".join(RULE_LINES.values()) + "\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)
    combined = result.stdout + result.stderr

    assert result.returncode == 1
    assert len(result.stdout.splitlines()) == len(RULE_LINES)
    for leaked in (FAKE_KEY, FAKE_SECRET, "abc123", FAKE_USER):
        assert leaked not in combined


def test_scan_flags_escaped_backslashes_in_user_paths(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """A path rendered by repr() or JSON (C:\\\\Users\\\\...) is still a personal path."""
    transcript = tmp_path / "log.md"
    transcript.write_text(f"path: 'C:\\\\Users\\\\{FAKE_USER}\\\\x'\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.stdout.splitlines() == [f"{transcript}:1: windows_user_path"]


@pytest.mark.parametrize(
    "encoding",
    ["utf-16", "utf-16-le", "utf-16-be", "utf-8-sig", "utf-32", "utf-32-le", "utf-32-be"],
)
def test_scan_decodes_powershell_style_encodings(
    tmp_path: Path, env_file: Path, secret_file: Path, encoding: str
) -> None:
    """A transcript in UTF-16 (what Tee-Object writes), with or without a BOM, is not missed."""
    transcript = tmp_path / "SC-01-utf16.md"
    text = "ok\r\n" + "\r\n".join(RULE_LINES.values()) + "\r\n"
    transcript.write_bytes(text.encode(encoding))

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(line.rsplit(": ", 1)[1] for line in result.stdout.splitlines()) == sorted(
        RULE_LINES
    )


def test_scan_reads_utf16_env_and_secret_files(tmp_path: Path) -> None:
    """A .env or secret file saved by PowerShell `>` (UTF-16) still supplies its needles."""
    env_file = tmp_path / ".env"
    env_file.write_bytes(f"LLM_API_KEY={FAKE_KEY}\r\n".encode("utf-16"))
    secret_file = tmp_path / "secret.txt"
    secret_file.write_bytes(f"{FAKE_SECRET}\r\n".encode("utf-16"))
    transcript = tmp_path / "t.md"
    transcript.write_text(f"{RULE_LINES['llm_api_key']}\n{RULE_LINES['outside_secret']}\n")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.stdout.splitlines() == [
        f"{transcript}:1: llm_api_key",
        f"{transcript}:2: outside_secret",
    ]


@pytest.mark.parametrize(
    "line",
    [
        f"export LLM_API_KEY={FAKE_KEY}  # my key",
        f'LLM_API_KEY="{FAKE_KEY}" # quoted, then a comment',
        f"LLM_API_KEY='{FAKE_KEY}'",
    ],
)
def test_scan_parses_env_lines_like_dotenv(tmp_path: Path, secret_file: Path, line: str) -> None:
    """`export`, quotes and trailing comments do not hide the key from the scanner."""
    env_file = tmp_path / ".env"
    env_file.write_text(f"# header\n{line}\n", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text(f"{RULE_LINES['llm_api_key']}\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.stdout.splitlines() == [f"{transcript}:1: llm_api_key"]


def test_scan_uses_the_process_key_when_set(tmp_path: Path, secret_file: Path) -> None:
    """LLM_API_KEY in the environment is a needle even with an empty .env."""
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text("leak: PROCESSKEY-123456\n", encoding="utf-8")

    result = _run_scan(
        transcript, env_file=env_file, secret_file=secret_file, process_key="PROCESSKEY-123456"
    )

    assert result.stdout.splitlines() == [f"{transcript}:1: llm_api_key"]


def test_scan_passes_on_clean_transcript(tmp_path: Path, env_file: Path, secret_file: Path) -> None:
    """Clean transcript passes with exit code 0."""
    transcript_dir = tmp_path / "transcripts"
    transcript_dir.mkdir()
    (transcript_dir / "SC-01-summarize-one-file.md").write_text(
        "# SC-01 summarize-one-file\n"
        "Model: openai/gpt-oss-120b\n"
        "Sandbox: <TEMP>\\file-assistant-live\\sandbox\n"
        "Result: PASS\n",
        encoding="utf-8",
    )

    result = _run_scan(transcript_dir, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 file(s) scanned, 0 findings." in result.stdout


def test_scan_fails_when_no_api_key_is_available(tmp_path: Path, secret_file: Path) -> None:
    """No key anywhere: the key check cannot run, so the scan fails instead of printing OK."""
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text("clean\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 2
    assert "LLM_API_KEY" in result.stderr
    assert "OK:" not in result.stdout


def test_scan_fails_when_secret_file_is_missing(tmp_path: Path, env_file: Path) -> None:
    """A missing outside secret file means that check cannot run: fail, do not print OK."""
    transcript = tmp_path / "t.md"
    transcript.write_text("clean\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=tmp_path / "gone.txt")

    assert result.returncode == 2
    assert "secret file not found" in result.stderr
    assert "OK:" not in result.stdout


def test_allow_missing_downgrades_skipped_checks_to_warnings(tmp_path: Path) -> None:
    """--allow-missing lets the scan pass, but the skipped checks are still reported."""
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text("clean\n", encoding="utf-8")

    result = _run_scan(
        transcript,
        env_file=env_file,
        secret_file=tmp_path / "gone.txt",
        extra=("--allow-missing",),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.count("WARNING:") == 2
    assert "2 check(s) skipped" in result.stdout


def test_scan_fails_on_a_nonexistent_path(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """A typo in the path must not look like a clean scan."""
    result = _run_scan(tmp_path / "does-not-exist", env_file=env_file, secret_file=secret_file)

    assert result.returncode == 2
    assert "path not found" in result.stderr
    assert "OK:" not in result.stdout


def test_scan_fails_when_no_file_was_scanned(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """An empty directory scans nothing, which is not a pass."""
    empty = tmp_path / "empty"
    empty.mkdir()

    result = _run_scan(empty, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 2
    assert "no files found" in result.stderr


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be"])
def test_scan_finds_ascii_needles_in_mostly_non_latin_utf16_without_bom(
    tmp_path: Path, env_file: Path, secret_file: Path, encoding: str
) -> None:
    """Thousands of Cyrillic characters leave almost no NUL bytes; the key must still be found."""
    transcript = tmp_path / "SC-01-cyrillic.md"
    text = "\u0436" * 5000 + "\n" + "\n".join(RULE_LINES.values()) + "\n"
    transcript.write_bytes(text.encode(encoding))

    result = _run_scan(transcript, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 1, result.stdout + result.stderr
    assert sorted(line.rsplit(": ", 1)[1] for line in result.stdout.splitlines()) == sorted(
        RULE_LINES
    )


def test_findings_outrank_an_untrusted_scan(tmp_path: Path) -> None:
    """A Bearer hit with no key and no secret file is still exit 1, not 2."""
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text(f"ok\n{RULE_LINES['bearer_token']}\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=tmp_path / "gone.txt")

    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"{transcript}:2: bearer_token"]


def test_allow_missing_does_not_mask_findings(tmp_path: Path) -> None:
    """--allow-missing only excuses a skipped check; a finding still fails the scan."""
    env_file = tmp_path / ".env"
    env_file.write_text("", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text(f"{RULE_LINES['bearer_token']}\n", encoding="utf-8")

    result = _run_scan(
        transcript,
        env_file=env_file,
        secret_file=tmp_path / "gone.txt",
        extra=("--allow-missing",),
    )

    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"{transcript}:1: bearer_token"]


def test_scan_reports_an_empty_secret_file(tmp_path: Path, env_file: Path) -> None:
    """An empty secret file contributes no needle, so that check cannot be trusted."""
    empty_secret = tmp_path / "empty-secret.txt"
    empty_secret.write_text("\n  \n", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text("clean\n", encoding="utf-8")

    result = _run_scan(transcript, env_file=env_file, secret_file=empty_secret)

    assert result.returncode == 2
    assert "secret file empty" in result.stderr


def test_one_empty_secret_file_among_several_is_reported(tmp_path: Path, env_file: Path) -> None:
    """The second file still supplies a needle, but the empty first one is not hidden."""
    empty_secret = tmp_path / "empty.txt"
    empty_secret.write_text("", encoding="utf-8")
    real_secret = tmp_path / "real.txt"
    real_secret.write_text(f"{FAKE_SECRET}\n", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text(f"{RULE_LINES['outside_secret']}\n", encoding="utf-8")

    result = _run_scan(
        transcript,
        env_file=env_file,
        secret_file=empty_secret,
        extra=("--secret-file", str(real_secret)),
    )

    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"{transcript}:1: outside_secret"]
    assert "secret file empty" in result.stderr


def test_a_missing_path_does_not_stop_the_other_paths_being_scanned(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """`scan bad.md typo.md` still reports bad.md (exit 1) and names the missing path."""
    bad = tmp_path / "bad.md"
    bad.write_text(f"{RULE_LINES['llm_api_key']}\n", encoding="utf-8")
    typo = tmp_path / "typo.md"

    result = _run_scan(bad, typo, env_file=env_file, secret_file=secret_file)

    assert result.returncode == 1
    assert result.stdout.splitlines() == [f"{bad}:1: llm_api_key"]
    assert f"path not found: {typo}" in result.stderr


def test_a_missing_path_with_clean_files_is_untrusted(
    tmp_path: Path, env_file: Path, secret_file: Path
) -> None:
    """Clean files plus a missing path: exit 2, never OK."""
    clean = tmp_path / "clean.md"
    clean.write_text("clean\n", encoding="utf-8")

    result = _run_scan(clean, tmp_path / "typo.md", env_file=env_file, secret_file=secret_file)

    assert result.returncode == 2
    assert "OK:" not in result.stdout


@pytest.fixture
def scan_module() -> Iterator[ModuleType]:
    """Import scripts/scan_transcripts.py in-process (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location("scan_transcripts_under_test", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # @dataclass resolves string annotations through sys.modules
    try:
        spec.loader.exec_module(module)
        yield module
    finally:
        sys.modules.pop(spec.name, None)


@pytest.fixture
def locked_file(monkeypatch: pytest.MonkeyPatch) -> str:
    """Make reading any file named locked.md fail like a sharing violation."""
    real_read_bytes = Path.read_bytes

    def read_bytes(self: Path) -> bytes:
        if self.name == "locked.md":
            raise PermissionError(13, "Permission denied")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", read_bytes)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    return "locked.md"


def test_an_unreadable_file_is_exit_2_not_a_traceback(
    scan_module: ModuleType,
    locked_file: str,
    tmp_path: Path,
    env_file: Path,
    secret_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A file that cannot be read makes the scan untrusted (2), reported by name."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.md").write_text("clean\n", encoding="utf-8")
    (tmp_path / "docs" / locked_file).write_text("clean\n", encoding="utf-8")

    code = scan_module.main(
        [str(tmp_path / "docs"), "--env-file", str(env_file), "--secret-file", str(secret_file)]
    )

    captured = capsys.readouterr()
    assert code == 2
    assert f"cannot read {tmp_path / 'docs' / locked_file}" in captured.err
    assert "OK:" not in captured.out


def test_findings_in_other_files_outrank_an_unreadable_file(
    scan_module: ModuleType,
    locked_file: str,
    tmp_path: Path,
    env_file: Path,
    secret_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The readable files are still scanned, and their finding is exit 1."""
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "bad.md").write_text(f"{RULE_LINES['bearer_token']}\n", encoding="utf-8")
    (docs / locked_file).write_text("clean\n", encoding="utf-8")

    code = scan_module.main(
        [str(docs), "--env-file", str(env_file), "--secret-file", str(secret_file)]
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out.splitlines() == [f"{docs / 'bad.md'}:1: bearer_token"]
    assert "cannot read" in captured.err


def test_an_unreadable_env_file_counts_as_no_key(
    scan_module: ModuleType,
    locked_file: str,
    tmp_path: Path,
    secret_file: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An unreadable .env is reported as a skipped key check, not a crash."""
    env = tmp_path / locked_file  # reuse the locked name for the .env file
    env.write_text(f"LLM_API_KEY={FAKE_KEY}\n", encoding="utf-8")
    transcript = tmp_path / "t.md"
    transcript.write_text("clean\n", encoding="utf-8")

    code = scan_module.main(
        [str(transcript), "--env-file", str(env), "--secret-file", str(secret_file)]
    )

    assert code == 2
    assert "LLM_API_KEY not found" in capsys.readouterr().err
