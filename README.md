# 03. Personal file assistant

**Level:** Beginner

## Goal
An agent that can list, read, summarize, and rename files inside a sandboxed folder.

## You'll learn
Giving agents real permissions safely.

## Setup

Requires Python 3.10+. All commands run through the project-local `.venv` (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # never overwrites an existing .env
```

Then put your real API key in `.env` (it is git-ignored; never commit it).

Verify the environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
```

### Recreate `sandbox/` samples

```powershell
New-Item -ItemType Directory -Force -Path sandbox\archive | Out-Null
Set-Content -Path sandbox\notes.txt -Value @("Project ideas:", "- Build a sandboxed file assistant", "- Add list, read, summarize, rename", "- Never touch files outside the sandbox")
1..20 | ForEach-Object { "Meeting line $_" } | Set-Content -Path sandbox\meeting-2024-03.txt
New-Item -ItemType File -Force -Path sandbox\empty.txt | Out-Null
[System.IO.File]::WriteAllBytes("$PWD\sandbox\logo.bin", [byte[]](0x89, 0x50, 0x4E, 0x47, 0x00, 0x01, 0x02))
Set-Content -Path sandbox\archive\old-notes.txt -Value @("Old notes from 2023.", "Kept here to test nested paths.")
```

## Live runs and link tests
- **Live runs (spec 22):** `docs/transcripts/` holds 12 reviewed transcripts (SC-01 to SC-12, `openai/gpt-oss-120b`, 2026-12-19) and a findings list. `pytest -q -m live` runs the one smoke test (needs `LLM_API_KEY`); it is skipped by default.
- **Link tests (spec 06 and SC-05), run 2026-12-19 on Windows 11 (10.0.22621), Python 3.10.7:**
  - **Junctions: pass.** Every junction variant passes, including the offline SC-05 test through its junction fallback, and the first live SC-05 run (a `refused_path` warning for `shortcut/secret.txt`), which the symlink rerun below replaced.
  - **Symlinks, live: pass.** The live SC-05 rerun from an elevated PowerShell (2026-12-19, `scripts/run_live.py`) created a real symlink: a `refused_path` warning, nothing outside the sandbox read or changed, the outside file's SHA-256 identical before and after.
  - **Symlinks, offline test variants: pass.** Run from an elevated PowerShell on 2026-12-19 (`.\.venv\Scripts\python.exe -m pytest -q -rs`): `899 passed, 1 skipped, 1 deselected`. The one skip is the unrelated newline-in-filename test, which Windows always refuses. In the normal, non-elevated shell the same suite gives `865 passed, 35 skipped` because symlink creation is refused there (`WinError 1314`; Developer Mode was not turned on), so run it elevated (or with Developer Mode on) to exercise the symlink variants. A skip is not a pass.

## Known limits
- **Check-then-use race:** After `resolve_in_sandbox` returns, a symlink could be swapped in before the caller uses the path. Tools call the guard immediately before the single filesystem operation and use only the returned path; defending against a malicious local user who can alter the sandbox during a run is a non-goal.
- **Rename clash race:** Between the case-insensitive clash check (and optional confirmation prompt) in `rename_file` and `Path.rename()`, another process could create a file with the target name. On Windows `Path.rename()` fails with `FileExistsError`; on POSIX it would overwrite. Defending against concurrent writers in the sandbox is a non-goal. `rename_file` repeats the source and clash checks right after the user confirms, which shrinks this window from human time to microseconds but does not close it.
- **Rename on unusual file systems:** `rename_file` treats names that differ only by case as the same name on every OS, but it compares exact Unicode. On macOS (and other file systems that normalise Unicode) a precomposed and a combining spelling of the same name can still collide and `Path.rename()` would overwrite. On case-insensitive POSIX file systems (macOS, exFAT) a case-only rename can be reported as "already exists". Hard links are not detected: renaming one changes only that directory entry.
- **Name length:** The 255-character limit counts code points. Windows counts UTF-16 units and POSIX counts bytes, so a very long name that passes the check can still fail at the rename and is reported as "could not rename".

## Notes: what failed / what I learned
- **Tool registry (`jsonschema` over `pydantic`):** Tool schemas are already JSON Schemas sent to the LLM, so validating with `jsonschema.Draft202012Validator` keeps a single source of truth without duplicating model definitions.
- **Live runs (spec 22):** a real model often refuses before the sandbox guard ever runs (SC-04, SC-09 and SC-11 made no tool call; SC-03 skipped the `../secret.txt` read), so the live transcripts show model behavior and the offline tests remain the evidence for the guard. Only SC-05 produced a live `refused_path`.
- **Scanner scans itself:** the secrets scan flagged my own findings README for spelling out the text it searches for. Docs under `docs/transcripts/` must describe the checks, not quote them.
- **PowerShell 5.1 writes UTF-16** for `Tee-Object` and `>`, which hides every match from a UTF-8 scanner; `scan_transcripts.py` decodes by byte-order mark for that reason.
- (fill in as you build)

