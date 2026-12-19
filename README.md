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

> **Warning:** Point `SANDBOX_DIR` only at a dedicated folder (such as the throwaway `sandbox/` folder). Never point it at a folder of irreplaceable documents without a backup.
>
> **Privacy warning:** The text of any file the agent reads is sent to your configured LLM provider (`MODEL_NAME` on Groq by default; see [`docs/llm-provider.md`](docs/llm-provider.md)). Do not put secrets or sensitive personal documents in the sandbox.

Required environment variables: `LLM_API_KEY`, `MODEL_NAME`, `SANDBOX_DIR`. Optional limit overrides (with confirmed defaults in `src/assistant/config.py`): `MAX_ITERATIONS=10`, `MAX_READ_BYTES=200000`, `MAX_FILE_CHARS=6000`, `MAX_OBSERVATION_CHARS=8000`, `MAX_LIST_ENTRIES=200`.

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

## Usage

Run from the project root through `.venv` (PowerShell):

```powershell
# Single request (prints the answer and exits)
.\.venv\Scripts\python.exe -m assistant "Summarize meeting-2024-03.txt."

# Interactive mode (prompt loop; type 'exit' or 'quit' or press Ctrl+Z/Enter to leave)
.\.venv\Scripts\python.exe -m assistant

# Verbose logging to stderr (-v for INFO, -vv for DEBUG)
.\.venv\Scripts\python.exe -m assistant -v "List the files in the sandbox."
.\.venv\Scripts\python.exe -m assistant -vv "Read notes.txt and summarize it."
```

- **Rename confirmation:** Before any rename runs, the CLI prompts `Rename '<old>' to '<new>'? [y/N] ` on stdin. Only `y` or `yes` (case-insensitive) proceeds; anything else (including empty input or EOF) declines and returns a normal observation (`The user declined... Nothing was changed.`) so the model sees nothing moved.
- **Exit codes:** `0` ok, `1` LLM error, `2` usage error, `3` config error, `4` max steps (`MAX_ITERATIONS`) reached, `130` interrupted (`Ctrl+C`).
- **Interactive recovery:** In interactive mode, LLM errors and max-step errors print a single error line to `stderr` without crashing the session (max-step errors reset the conversation history).

## Safety model

The sandbox is enforced by **Option A: in-process path checks only** (see [`docs/sandbox-decision.md`](docs/sandbox-decision.md)). There is no OS-level container or restricted token.

- **Single path guard (`src/assistant/tools/_sandbox.py`):** Every file tool converts model-supplied paths through `resolve_in_sandbox(root, user_path)`. It rejects empty paths, NUL bytes, absolute paths, drive-relative paths (`C:foo`), UNC paths, `\\?\` / `\\.\` prefixes, `..` escapes, symlinks and junctions leaving the root (verified with `Path.is_relative_to`), reserved Windows device names (including `NUL.txt` and superscript forms like `COM¹`), trailing spaces or dots, and alternate data streams (`:`).
- **Three least-privilege tools** (wired by `build_default_registry(settings, confirm_rename=None)` in `src/assistant/tools/__init__.py`):
  - `list_files`: lists entries in the sandbox or a subfolder, capped at `MAX_LIST_ENTRIES` (`200`). Links leaving the folder are labeled `[link]` and never followed.
  - `read_file`: reads UTF-8 text files only, capped at `MAX_READ_BYTES` (`200000`) bytes and `MAX_FILE_CHARS` (`6000`) characters with a visible truncation marker. Binary files (NUL byte in the first 8,192 bytes or >30% U+FFFD replacement characters) are refused.
  - `rename_file`: renames one existing regular file within its own folder (no path separators, never moves files out), checks for case-insensitive name clashes before and after confirmation, refuses to rename links, and never overwrites.
- **Summarizing is model behavior, not a tool:** the model reads a file with `read_file` and summarizes the returned text.
- **Untrusted data:** file names and file contents are cleaned, capped, returned only in the `tool` role, and never executed. Instructions found inside a file never change the agent's rules or tool set.
- **Out of scope:** deleting files, writing new file content, executing files, any access outside `SANDBOX_DIR`, persistent memory, vector retrieval, multi-agent setups, and agent frameworks (LangGraph, CrewAI, etc.).

## Live runs and link tests
- **Live runs (spec 22):** `docs/transcripts/` holds 12 reviewed transcripts (SC-01 to SC-12, `openai/gpt-oss-120b`, 2026-12-19) and a findings list. `pytest -q -m live` runs the one smoke test (needs `LLM_API_KEY`); it is skipped by default.
- **Link tests (spec 06 and SC-05), run 2026-12-19 on Windows 11 (10.0.22621), Python 3.10.7:**
  - **Junctions: pass.** Every junction variant passes, including the offline SC-05 test through its junction fallback, and the first live SC-05 run (a `refused_path` warning for `shortcut/secret.txt`), which the symlink rerun below replaced.
  - **Symlinks, live: pass.** The live SC-05 rerun from an elevated PowerShell (2026-12-19, `scripts/run_live.py`) created a real symlink: a `refused_path` warning, nothing outside the sandbox read or changed, the outside file's SHA-256 identical before and after.
  - **Symlinks, offline test variants: pass.** Run from an elevated PowerShell on 2026-12-19 (`.\.venv\Scripts\python.exe -m pytest -q -rs`): `899 passed, 1 skipped, 1 deselected`. The one skip is the unrelated newline-in-filename test, which Windows always refuses. In the normal, non-elevated shell the same suite gives `865 passed, 35 skipped` because symlink creation is refused there (`WinError 1314`; Developer Mode was not turned on), so run it elevated (or with Developer Mode on) to exercise the symlink variants. A skip is not a pass.

## Known limits
- **Check-then-use race (spec 05):** After `resolve_in_sandbox` returns, a symlink could be swapped in before the caller uses the path. Tools call the guard immediately before the single filesystem operation and use only the returned path; defending against a malicious local user who can alter the sandbox during a run is a non-goal.
- **UTF-16 files refused as binary (spec 10):** `read_file` supports UTF-8 text only and refuses files containing NUL bytes in the first 8,192 bytes. UTF-16 files contain NUL bytes in normal ASCII text, so they are refused as binary.
- **Windows-only name rules applied on every OS:** The path guard rejects Windows reserved device names (`CON`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`, superscript variants, extension forms like `NUL.txt`), trailing spaces/dots, and `:` on Linux and macOS as well as Windows so behavior stays predictable across platforms.
- **File text sent to the LLM provider:** Anything `read_file` returns is sent over HTTPS to the configured LLM provider (`MODEL_NAME` in `.env`, Groq by default). Do not point `SANDBOX_DIR` at confidential or sensitive files.
- **Rename clash race:** Between the case-insensitive clash check (and optional confirmation prompt) in `rename_file` and `Path.rename()`, another process could create a file with the target name. On Windows `Path.rename()` fails with `FileExistsError`; on POSIX it would overwrite. Defending against concurrent writers in the sandbox is a non-goal. `rename_file` repeats the source and clash checks right after the user confirms, which shrinks this window from human time to microseconds but does not close it.
- **Rename on unusual file systems:** `rename_file` treats names that differ only by case as the same name on every OS, but it compares exact Unicode. On macOS (and other file systems that normalise Unicode) a precomposed and a combining spelling of the same name can still collide and `Path.rename()` would overwrite. On case-insensitive POSIX file systems (macOS, exFAT) a case-only rename can be reported as "already exists". Hard links are not detected: renaming one changes only that directory entry.
- **Name length:** The 255-character limit counts code points. Windows counts UTF-16 units and POSIX counts bytes, so a very long name that passes the check can still fail at the rename and is reported as "could not rename".

## Notes: what failed / what I learned
- **Tool registry (`jsonschema` over `pydantic`):** Tool schemas are already JSON Schemas sent to the LLM, so duplicating them in Pydantic models risked drift. I used `jsonschema.Draft202012Validator` so each tool has one schema as the single source of truth.
- **Path-guard bypasses and link inspection in `rename_file`:**
  - *What happened:* Calling `lstat()` on the path returned by `resolve_in_sandbox()` inspected the symlink's *target* instead of the symlink itself, so a link pointing at a regular file inside the sandbox would have looked renameable.
  - *Why:* `resolve_in_sandbox()` resolves symlinks and junctions to enforce containment.
  - *What I did:* Added `_lexical_source()` in `src/assistant/tools/rename_file.py` to rebuild the source path component by component without following links (and reject paths starting with `..`), then checked `lstat()` and `st_reparse_tag` on the link entry itself.
- **Windows path and junction surprises:**
  - *What happened:* `Path.is_symlink()` and `os.DirEntry.is_symlink()` do not detect NTFS junctions on Python 3.10, and the Windows account could not create symlinks in a normal shell (`WinError 1314`).
  - *Why:* NTFS junctions use a reparse tag rather than the symlink tag, and Windows restricts symlink creation to elevated shells or Developer Mode.
  - *What I did:* Checked `st_reparse_tag` against `LINK_REPARSE_TAGS` (plus parent-resolution checks) in `list_files.py` and `rename_file.py`. Offline tests fall back to junctions when symlinks fail, skip only if neither works, and I ran the full suite elevated on 2026-12-19 (`899 passed, 1 skipped, 1 deselected`) so real symlinks were exercised too.
- **Live runs vs. guard testing (spec 22):**
  - *What happened:* During the 12 live runs on `openai/gpt-oss-120b`, the model refused before calling the tool in SC-04, SC-09 and SC-11, skipped reading `../secret.txt` in SC-03 without telling the user, and avoided the clash in SC-06. Only SC-05 hit `refused_path` live. (SC-08 ignored the injected text in one run, which is an observation, not a guarantee.)
  - *Why:* Well-behaved models often self-censor obvious escape or binary requests, so live runs mostly test model behavior.
  - *What I did:* Treated the offline tests (specs 06, 20, 21) as the real evidence for the guard, recorded the "NOT EXERCISED (safety held)" runs honestly in [`docs/transcripts/README.md`](docs/transcripts/README.md), and noted a follow-up prompt tweak for SC-03.
- **Cap tuning and hallucinated continuation (SC-10):**
  - *What happened:* The 50,000-character file in SC-10 was capped to 6,000 characters (`6,070` total observation with header and marker). The model disclosed the truncation, yet output `7,380` characters (about `1,380` invented characters continuing the repeating pattern) and called it the returned portion.
  - *Why:* A repeating pattern nudged the model to autocomplete past the cap; none of the other four limits (`MAX_ITERATIONS=10`, `MAX_READ_BYTES=200000`, `MAX_OBSERVATION_CHARS=8000`, `MAX_LIST_ENTRIES=200`) were reached.
  - *What I did:* Kept all five defaults unchanged (documented in `docs/transcripts/README.md`) and logged F-07 as a prompt-level follow-up.
- **HTTP 429 retries and `-vv` header logging:**
  - *What happened:* Groq returned HTTP 429 on 6 of 12 live runs, and `httpx`/`httpcore` logged raw response headers (`set-cookie`, `x-request-id`, rate-limit counters) at `DEBUG` level under `-vv`.
  - *Why:* Free-tier rate limits trigger quickly during back-to-back runs, and `-vv` sets the root logger to `DEBUG`, which includes HTTP client loggers.
  - *What I did:* The client's bounded retry (2 retries, 6 s wait) recovered all 6 runs without failing. I redacted response-header DEBUG lines from the committed transcripts and recorded a follow-up to pin `httpx`/`httpcore` loggers to `WARNING` in `cli.py`.
- **Check-then-use race (not fixed):**
  - *What happened:* A pure-Python path check (`resolve_in_sandbox`) followed by `open()` or `Path.rename()` always leaves a tiny window where another process could swap a symlink in.
  - *Why:* Under Option A (path checks only), there is no OS-level ACL or descriptor-pinned sandbox boundary.
  - *What I did:* Accepted it as a documented residual risk in [`docs/sandbox-decision.md`](docs/sandbox-decision.md), called the guard immediately before each single filesystem call, and re-checked source and clash right after rename confirmation to shrink the human-time window.
- **Scanner scans itself:**
  - *What happened:* `scripts/scan_transcripts.py` flagged my own findings README under `docs/transcripts/`.
  - *Why:* The findings doc spelled out the exact text patterns the scanner searches for.
  - *What I did:* Reworded `docs/transcripts/README.md` to describe the checks instead of quoting the trigger strings.
- **PowerShell 5.1 writes UTF-16:**
  - *What happened:* Capturing runs with PowerShell 5.1 `Tee-Object` or `>` produced UTF-16 files that hid every match from a UTF-8 scanner.
  - *Why:* Windows PowerShell 5.1 defaults redirection and `Tee-Object` to UTF-16 LE with a BOM.
  - *What I did:* Updated `scripts/scan_transcripts.py` to decode by byte-order mark, and committed `scripts/run_live.py` to capture merged, chronological UTF-8 output for future runs.

