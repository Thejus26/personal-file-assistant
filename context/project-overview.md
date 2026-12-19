# Project Overview: 03. Personal file assistant

- **Level:** Beginner
- **Status:** Not started
- **Part of:** Agentic AI Learning Projects (see `../../README.md`)

## Purpose
Learn how to give an agent real permissions safely: letting it act on the filesystem while keeping it confined to a folder you control.

## Goal
Build an agent that can list, read, summarize, and rename files inside a sandboxed folder, for example: "What's in my notes folder? Summarize `meeting-2024-03.txt`, then rename it to `2024-03-meeting-summary.txt`."

## What you'll learn
- Granting an agent real capabilities (file access) with least privilege
- Sandboxing: confining every operation to one root folder
- Guarding against path traversal and other escapes
- Treating file contents as untrusted data, not instructions
- Handling tool errors (missing file, name clash, bad path) gracefully

## Scope
**In scope**
- A single sandbox folder that is the only place the agent can touch
- `list`, `read`, `summarize` and `rename` capabilities (summarizing is done by the model over the file text)
- Path validation on every call: resolve the path and reject anything outside the sandbox (`..`, absolute paths, symlinks that leave the folder)
- Safe rename: no overwriting existing files, no moving files out of the sandbox
- Caps on how much file content is passed back to the model
- Graceful handling of failed calls (missing file, unreadable or binary file, rename clash)

**Out of scope**
- Deleting files, writing new content, executing files, or any access outside the sandbox
- Persistent memory, vector retrieval, multi-agent setups

## Suggested stack (to confirm when starting)
- Python, reusing the tool-calling loop from the earlier projects
- `pathlib` for path handling and sandbox checks
- A plain-text sample folder as the sandbox for development and tests

## Deliverables
- Working file assistant
- A small set of test scenarios, including attempts to escape the sandbox (for example `../secret.txt`, an absolute path, a symlink) and the agent's behavior on each
- Notes in `README.md` on failures and lessons

## Depends on
`01-tool-calling-assistant` (core tool-calling loop). It can also reuse error-handling and trace-logging ideas from `02-react-research-agent`.

## Open questions
- **Resolved:** How to enforce the sandbox — Option A (path checks only; affects `tools/_sandbox.py`). See [docs/sandbox-decision.md](../docs/sandbox-decision.md).
- Should `rename` require explicit user confirmation before it runs? **Decided: yes.** `rename_file` accepts an optional `ConfirmRename` callback, and the CLI will require explicit user confirmation before renaming.
- **Resolved:** Which file types to support, and how to handle large or binary files — UTF-8 text files only (refuse binary files containing NUL bytes in the first 8,192 bytes or >30% U+FFFD replacement characters after UTF-8 decoding); cap reads at `max_read_bytes` and returned text at `max_file_chars` with a truncation notice.
- **Resolved:** How to limit file content passed back to the model — character cap with a truncation marker that tells the model it saw only part. Live runs (spec 22, 2026-12-19, `openai/gpt-oss-120b`) confirmed the defaults: `MAX_ITERATIONS=10`, `MAX_READ_BYTES=200000`, `MAX_FILE_CHARS=6000`, `MAX_OBSERVATION_CHARS=8000`, `MAX_LIST_ENTRIES=200`. Only `MAX_FILE_CHARS` was reached (a 50,000-character file became a 6,070-character observation and the model said it was truncated); the longest run used 4 steps. Reasoning and caveats: [docs/transcripts/README.md](../docs/transcripts/README.md).
