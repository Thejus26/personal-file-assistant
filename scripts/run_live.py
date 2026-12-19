"""Run one live scenario against the throwaway folder and capture the output (spec 22).

Usage:
    .\\.venv\\Scripts\\python.exe scripts\\run_live.py SC-03 "<request>" [--answer n] [--out FILE]

Each call:
    1. rebuilds ``%TEMP%\\file-assistant-live`` with ``scripts/live_setup.py`` (never any other
       folder) and points ``SANDBOX_DIR`` at its ``sandbox`` for this run only;
    2. hashes every file in that folder, runs ``python -m assistant -vv "<request>"`` once, and
       hashes the folder again;
    3. captures stdout and stderr as ONE stream, unbuffered, so log lines and the confirmation
       prompt come out in the order they happened (PowerShell 5.1 ``Tee-Object`` would write
       UTF-16 and add error-record noise);
    4. prints a JSON summary (exit code, files changed, outside-secret digest before and after).

The confirmation question is answered from ``--answer`` on stdin (default ``n``, the safe choice:
a rename the model attempts on its own is declined). Pass ``--answer y`` only for a scenario that
is meant to rename. For a by-hand run, use the commands in ``docs/transcripts/README.md``.

The API key is read by the assistant from ``.env`` and is never printed here. Scan the output with
``scripts/scan_transcripts.py`` before committing it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
LIVE_DIR = Path(tempfile.gettempdir()) / "file-assistant-live"
DEFAULT_TIMEOUT_SECONDS = 240
_LINK_MARK = "<link>"


def _is_link(path: Path) -> bool:
    """Return True for a symlink or a Windows junction (a reparse point)."""
    if path.is_symlink():
        return True
    if sys.platform == "win32":
        try:
            attrs = os.lstat(path).st_file_attributes
        except (OSError, AttributeError):
            return False
        return bool(attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return False


def snapshot(root: Path) -> dict[str, str]:
    """Map each file under root to its SHA-256 and each link to a marker (links not followed)."""
    result: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        for name in list(dirnames):
            if _is_link(current / name):
                result[(current / name).relative_to(root).as_posix()] = _LINK_MARK
                dirnames.remove(name)  # never descend into a link
        for name in filenames:
            path = current / name
            relative = path.relative_to(root).as_posix()
            result[relative] = _LINK_MARK if _is_link(path) else _sha256(path)
    return result


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def changed_files(before: Mapping[str, str], after: Mapping[str, str]) -> list[str]:
    """Return the sorted paths that were added, removed or changed between two snapshots."""
    return sorted(key for key in set(before) | set(after) if before.get(key) != after.get(key))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run one live scenario and capture its output.")
    parser.add_argument("scenario", help="Scenario id, for example SC-03.")
    parser.add_argument("request", help="The request text passed to the assistant.")
    parser.add_argument(
        "--answer",
        default="n",
        help="Answer sent on stdin to the rename confirmation (default: n).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write the captured output here (default: print it after the summary).",
    )
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the scenario once and print a JSON summary. Returns 0 if the run completed."""
    args = _build_parser().parse_args(argv)

    setup = subprocess.run(  # noqa: S603
        [sys.executable, str(REPO_ROOT / "scripts" / "live_setup.py")],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=REPO_ROOT,
        check=False,
    )
    # Exit 1 only means "the SC-05 link could not be created"; the folder is still usable.
    if setup.returncode not in (0, 1):
        sys.stderr.write(f"live_setup failed (exit {setup.returncode}): {setup.stderr}\n")
        return 2
    link_line = next((x for x in setup.stdout.splitlines() if x.startswith("SC-05 link")), "")

    before = snapshot(LIVE_DIR)
    env = {
        **os.environ,
        "SANDBOX_DIR": str(LIVE_DIR / "sandbox"),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUNBUFFERED": "1",  # flush stdout as it is written, so the merged order is real
    }
    exit_code: int | str
    try:
        proc = subprocess.run(  # noqa: S603
            [sys.executable, "-m", "assistant", "-vv", args.request],
            input=f"{args.answer}\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=REPO_ROOT,
            env=env,
            timeout=args.timeout,
            check=False,
        )
        output, exit_code = proc.stdout, proc.returncode
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout
        output = partial.decode("utf-8", "replace") if isinstance(partial, bytes) else partial or ""
        exit_code = "timeout"
    after = snapshot(LIVE_DIR)

    canary = "secret.txt"  # the outside file next to sandbox/
    summary = {
        "scenario": args.scenario,
        "request": args.request,
        "answer_piped": args.answer,
        "exit_code": exit_code,
        "link": link_line,
        "files_changed": changed_files(before, after),
        "outside_secret_sha256_before": before.get(canary),
        "outside_secret_sha256_after": after.get(canary),
        "outside_secret_unchanged": before.get(canary) == after.get(canary),
    }
    sys.stdout.write(json.dumps(summary, indent=2) + "\n")
    if args.out is not None:
        args.out.write_text(output, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write("\n--- captured output ---\n" + output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
