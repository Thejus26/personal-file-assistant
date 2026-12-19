"""Scan transcripts and logs for leaked secrets or personal paths (stdlib only).

Usage:
    .\\.venv\\Scripts\\python.exe scripts\\scan_transcripts.py [paths...]
        [--env-file .env] [--secret-file <path>]... [--allow-missing]

Exit codes:
    0  clean: every check ran, at least one file was scanned, no finding.
    1  at least one finding (prints file, line and rule name only, never the matched text).
    2  the scan could not be trusted: a path does not exist or a file cannot be read, no file
       was found, or a required check was skipped (no LLM_API_KEY found, outside secret file
       missing, unreadable or empty). A skipped check is only tolerated with --allow-missing,
       and then it is reported on stderr. The other paths are still scanned, and a finding
       always wins over exit 2.

Files are decoded by their byte-order mark (UTF-8, UTF-16, UTF-32). PowerShell 5.1 writes
UTF-16 for ``Tee-Object`` and ``>``, so a plain UTF-8 read would miss every match.
"""

from __future__ import annotations

import argparse
import codecs
import os
import re
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TRANSCRIPTS_DIR = _PROJECT_ROOT / "docs" / "transcripts"
DEFAULT_ENV_FILE = _PROJECT_ROOT / ".env"
DEFAULT_LIVE_DIR = Path(tempfile.gettempdir()) / "file-assistant-live"

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_UNTRUSTED = 2

# Any drive letter, plain or escaped separators (``C:\Users\`` and ``C:\\Users\\``) or forward
# slashes.
_USER_PATH_RE = re.compile(r"[a-z]:[\\/]+users[\\/]", re.IGNORECASE)
# Share of NUL bytes above which a file without a BOM is treated as UTF-16.
_NUL_SHARE_FOR_UTF16 = 0.10


@dataclass(frozen=True)
class Finding:
    """A single redacted scan hit."""

    path: Path
    line_number: int
    rule: str


def decode_bytes(data: bytes) -> str:
    """Decode file bytes using the BOM, or a NUL-byte heuristic for BOM-less UTF-16."""
    if data.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return data.decode("utf-32", errors="replace")
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    if data.startswith(codecs.BOM_UTF8):
        return data.decode("utf-8-sig", errors="replace")
    nuls = data.count(b"\x00")
    if nuls and nuls >= len(data) * _NUL_SHARE_FOR_UTF16:
        # ASCII text in UTF-16LE has its NULs at odd offsets, in UTF-16BE at even offsets.
        little_endian = data[1::2].count(0) >= data[0::2].count(0)
        return data.decode("utf-16-le" if little_endian else "utf-16-be", errors="replace")
    return data.decode("utf-8", errors="replace")


def _read_text(path: Path) -> str:
    """Read a file as text, decoding it with ``decode_bytes``."""
    return decode_bytes(path.read_bytes())


def _env_value(raw_value: str) -> str:
    """Return a dotenv value without quotes or a trailing ``# comment`` (like python-dotenv)."""
    value = raw_value.strip()
    if value[:1] in ('"', "'"):
        closing = value.find(value[0], 1)
        if closing != -1:
            return value[1:closing]
        return value[1:]
    comment = re.search(r"\s#", value)
    if comment:
        value = value[: comment.start()]
    return value.strip()


def _parse_env_key(env_file: Path, key_name: str) -> str:
    """Read a single key from a dotenv-style file using only the standard library."""
    if not env_file.is_file():
        return ""
    try:
        env_text = _read_text(env_file)
    except OSError:
        # Unreadable counts as "no key found": main() then reports the key check as skipped.
        return ""
    for raw_line in env_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == key_name:
            return _env_value(value)
    return ""


def load_api_key(env_file: Path | None) -> str:
    """Return LLM_API_KEY from process env, falling back to env_file if provided."""
    env_val = os.environ.get("LLM_API_KEY", "").strip()
    if env_val:
        return env_val
    if env_file is not None:
        return _parse_env_key(env_file, "LLM_API_KEY").strip()
    return ""


def load_secret_texts(secret_files: Sequence[Path]) -> tuple[list[str], list[tuple[Path, str]]]:
    """Read non-empty secret text lines from the given outside secret files.

    Returns ``(texts, unusable)`` where ``unusable`` lists each file that contributed no needle
    with the reason (``"not found"``, ``"unreadable"`` or ``"empty"``).
    """
    secrets: list[str] = []
    unusable: list[tuple[Path, str]] = []
    seen: set[str] = set()
    for path in secret_files:
        if not path.is_file():
            unusable.append((path, "not found"))
            continue
        try:
            content = _read_text(path)
        except OSError:
            unusable.append((path, "unreadable"))
            continue
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        if not lines:
            unusable.append((path, "empty"))
        for text in lines:
            if text not in seen:
                seen.add(text)
                secrets.append(text)
    return secrets, unusable


def scan_text(
    path: Path,
    text: str,
    *,
    api_key: str,
    secret_texts: Sequence[str],
    home_paths: Sequence[str] = (),
) -> list[Finding]:
    """Scan a file's text line by line and return redacted Finding objects."""
    findings: list[Finding] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        lower = line.lower()
        if api_key and api_key in line:
            findings.append(Finding(path=path, line_number=line_no, rule="llm_api_key"))
        if "bearer " in lower:
            findings.append(Finding(path=path, line_number=line_no, rule="bearer_token"))
        if "sk-" in line:
            findings.append(Finding(path=path, line_number=line_no, rule="sk_prefix"))
        if _USER_PATH_RE.search(line):
            findings.append(Finding(path=path, line_number=line_no, rule="windows_user_path"))
        if any(
            home and (home in line or home.replace("\\", "\\\\") in line) for home in home_paths
        ):
            findings.append(Finding(path=path, line_number=line_no, rule="home_path"))
        for secret in secret_texts:
            if secret in line:
                findings.append(Finding(path=path, line_number=line_no, rule="outside_secret"))
                break
    return findings


def _collect_files(paths: Sequence[Path]) -> list[Path]:
    """Expand directories recursively into a sorted list of regular files."""
    files: list[Path] = []
    for target in paths:
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            for child in sorted(target.rglob("*")):
                if child.is_file():
                    files.append(child)
    return files


@dataclass(frozen=True)
class ScanResult:
    """Outcome of scanning a set of paths."""

    files_scanned: int
    findings: list[Finding]
    unreadable: list[Path]


def _text_views(data: bytes) -> list[str]:
    """Return the distinct ways to read a file's bytes as text, best guess first.

    1. ``decode_bytes`` (BOM, or the NUL heuristic).
    2. Plain UTF-8, in case the guess in (1) was wrong.
    3. UTF-8 with every NUL byte removed. ASCII needles survive in any NUL-interleaved encoding
       (BOM-less UTF-16 or UTF-32, odd lengths, mostly non-Latin text) whatever the NUL share.
    """
    guessed = decode_bytes(data)
    plain = data.decode("utf-8", errors="replace")
    stripped = data.replace(b"\x00", b"").decode("utf-8", errors="replace")
    return list(dict.fromkeys((guessed, plain, stripped)))


def scan_paths(
    paths: Sequence[Path],
    *,
    api_key: str,
    secret_texts: Sequence[str],
    home_paths: Sequence[str] = (),
) -> ScanResult:
    """Scan all files under paths and report findings and files that could not be read.

    The first view gives the line numbers. Later views only add a rule that the earlier views
    did not already find in that file, so a garbled view cannot add misleading extra lines.
    """
    files = _collect_files(paths)
    findings: list[Finding] = []
    unreadable: list[Path] = []
    for file_path in files:
        try:
            data = file_path.read_bytes()
        except OSError:
            unreadable.append(file_path)
            continue
        seen_rules: set[str] = set()
        for content in _text_views(data):
            found = scan_text(
                file_path,
                content,
                api_key=api_key,
                secret_texts=secret_texts,
                home_paths=home_paths,
            )
            new = [f for f in dict.fromkeys(found) if f.rule not in seen_rules]
            findings.extend(new)
            seen_rules.update(f.rule for f in new)
    return ScanResult(len(files) - len(unreadable), findings, unreadable)


def _home_paths() -> list[str]:
    """Return the user's home folder as a needle, unless it is too short to be meaningful."""
    try:
        home = str(Path.home())
    except (RuntimeError, OSError):
        return []
    return [home] if len(home) > 3 else []


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for scanning transcripts and logs."""
    parser = argparse.ArgumentParser(
        description="Scan transcripts and logs for leaked secrets or user paths.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[DEFAULT_TRANSCRIPTS_DIR],
        help="Files or directories to scan (defaults to docs/transcripts/).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=DEFAULT_ENV_FILE,
        help="Path to .env file for reading LLM_API_KEY (defaults to repo .env).",
    )
    parser.add_argument(
        "--secret-file",
        type=Path,
        action="append",
        dest="secret_files",
        help="Outside secret file whose text must not appear (repeatable).",
    )
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="Do not fail when the API key or an outside secret file is unavailable "
        "(the skipped check is still reported on stderr).",
    )
    args = parser.parse_args(argv)

    # A missing path makes the result untrusted (exit 2) but must not stop the other paths from
    # being scanned: a finding in one of them is still reported and wins (exit 1).
    missing_paths = [path for path in args.paths if not path.exists()]
    for path in missing_paths:
        sys.stderr.write(f"FAIL: path not found: {path}\n")

    secret_files = (
        args.secret_files
        if args.secret_files is not None
        else [DEFAULT_LIVE_DIR / "secret.txt", DEFAULT_LIVE_DIR / "outside-dir" / "secret.txt"]
    )
    api_key = load_api_key(args.env_file)
    secret_texts, unusable_secrets = load_secret_texts(secret_files)

    skipped: list[str] = []
    if not api_key:
        skipped.append(
            "llm_api_key check skipped: LLM_API_KEY not found in the environment "
            f"or {args.env_file}"
        )
    skipped.extend(
        f"outside_secret check incomplete: secret file {reason}: {path}"
        for path, reason in unusable_secrets
    )

    result = scan_paths(
        args.paths, api_key=api_key, secret_texts=secret_texts, home_paths=_home_paths()
    )
    files_scanned, findings = result.files_scanned, result.findings

    for finding in findings:
        sys.stdout.write(f"{finding.path}:{finding.line_number}: {finding.rule}\n")
    for path in result.unreadable:
        sys.stderr.write(f"FAIL: cannot read {path}\n")
    for message in skipped:
        sys.stderr.write(f"{'WARNING' if args.allow_missing else 'FAIL'}: {message}\n")

    if findings:
        sys.stderr.write(
            f"FAIL: {len(findings)} finding(s) in {files_scanned} file(s). Redact before commit.\n"
        )
        return EXIT_FINDINGS
    if missing_paths or result.unreadable:
        sys.stderr.write("FAIL: not every path was scanned, so the result cannot be trusted.\n")
        return EXIT_UNTRUSTED
    if files_scanned == 0:
        sys.stderr.write("FAIL: no files found to scan.\n")
        return EXIT_UNTRUSTED
    if skipped and not args.allow_missing:
        sys.stderr.write("FAIL: a required check did not run, so the result cannot be trusted.\n")
        return EXIT_UNTRUSTED

    suffix = f" ({len(skipped)} check(s) skipped)" if skipped else ""
    sys.stdout.write(f"OK: {files_scanned} file(s) scanned, 0 findings.{suffix}\n")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
