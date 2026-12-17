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

## Known limits
- **Check-then-use race:** After `resolve_in_sandbox` returns, a symlink could be swapped in before the caller uses the path. Tools call the guard immediately before the single filesystem operation and use only the returned path; defending against a malicious local user who can alter the sandbox during a run is a non-goal.

## Notes: what failed / what I learned
- **Tool registry (`jsonschema` over `pydantic`):** Tool schemas are already JSON Schemas sent to the LLM, so validating with `jsonschema.Draft202012Validator` keeps a single source of truth without duplicating model definitions.
- (fill in as you build)

