# 23. Documentation and Close-Out

- **Roadmap source**: `spec-roadmap.md`, Sprint 5 > Task 5.6 (subtasks 5.6.1 to 5.6.4)
- **Branch**: `feature/docs-closeout`
- **Estimate**: 7.5 h
- **Status**: Not started

## 1. Overview

Finishes the project: the README notes (deliverable 3), documents synchronized with the final code, stale project 02 configuration replaced, and a final fresh-clone verification.

Business value: the overview's third deliverable is the learning record ("what failed, what I learned"). The other documents are the instructions that future work and AI agents rely on, so they must describe this project and not the previous one.

Relation to the roadmap: last task of Sprint 5.

## 2. Goals and Non-Goals

**Goals**
- README notes, setup and usage.
- Context documents and agent configuration matching the code.
- A verified clean setup.

**Non-goals**
- New features or code changes beyond small corrections found during the sync.
- CI or deployment.

## 3. Functional Requirements

1. `README.md` keeps the existing title, level and goal lines, and its "You'll learn" text, and replaces `(fill in as you build)` with sections: **Setup** (the commands from `code-build.md`), **Usage** (the CLI forms and the rename confirmation), **Safety model** (the guard, the three tools, what is out of scope), **Notes: what failed / what I learned**, **Known limits**.
2. The Notes section has at least five concrete entries, each in the form "what happened, why, what I did". Topics to cover where they occurred: path-guard bypasses found while testing, Windows path surprises, link tests that were skipped or run, how the real model reacted to refusals and injected text, cap tuning, and the check-then-use race.
3. **Known limits** lists: the check-then-use race (spec 05), UTF-16 files refused as binary (spec 10), Windows-only name rules applied on every OS, and that the text of any file the agent reads is sent to the LLM provider.
4. The README tells the user to point `SANDBOX_DIR` only at a dedicated folder and never at a folder of irreplaceable documents without a backup.
5. `context/project-overview.md`: Status is updated, every open question is marked resolved with a pointer to the decision (specs 04, 10, 11, 22), and the "Suggested stack" is replaced by the final stack.
6. `context/project-structure.md` and `context/code-build.md` match the final layout, module list, commands, environment variables and `build_default_registry` signature; every file named in them exists, and every source file is named in them.
7. `context/coding-standards.md` is updated for any rule that changed during implementation.
8. The stale project 02 configuration is replaced: `.claude/rules/python-standards.md` and its mirror `.agents/rules/python-standards.md` are rewritten as the condensed form of `context/coding-standards.md` (this item is inferred; the source files do not list it), and the `code-scanner` agent descriptions (`.claude/agents/code-scanner.md` and `.agents/agents/code-scanner/agent.md`) are rewritten for the file assistant (sandbox bypass, destructive APIs, prompt injection through file contents, secret leaks, error-handling gaps, standards violations).
9. `context/current-feature.md` and `context/feature-history.md` reflect the completed features.
10. `CLAUDE.md` and `AGENTS.md`: the "Known stale docs" section is removed once requirement 8 is done, and any changed command or path is corrected.
11. Fresh-clone check: clone to a new folder, run the setup commands, then the four gates. All pass.
12. Repository hygiene: `git ls-files` (restricted to this project folder) lists no `.env`, `.venv/`, `sandbox/` content, cache folders or `graphify-out/`; `git status` is clean after the run.
13. Roadmap housekeeping: `spec-roadmap.md` checkboxes are ticked and the "Open Questions" section is updated to show what was decided and where.

## 4. Non-Functional Requirements

- **Accuracy**: no document describes a module, command or behavior that does not exist; verified by a checklist walk-through in the PR.
- **Reproducibility**: the setup instructions work from a clean clone without extra steps.
- **Honesty**: the notes record real failures, including ones not fixed.

## 5. User Stories

**US-1: New reader**
- Given someone who has never seen the project
- When they read `README.md`
- Then they can set it up, run it on the sample sandbox, and understand the safety model.

**US-2: Right guidance for AI agents**
- Given an AI coding agent opening the repository
- When it reads `CLAUDE.md`, `AGENTS.md` and the rules
- Then nothing mentions search, fetch or ReAct traces.

**US-3: Clean clone**
- Given a fresh clone
- When the setup commands and four gates run
- Then all succeed and the tree stays clean.

## 6. Dependencies

- Specs 01 to 22 (everything built and the live review finished).
- Tools: git.

## 7. Data Model and Key Entities

None. Documents touched: `README.md`, `context/*.md`, `.claude/rules/python-standards.md`, `.agents/rules/python-standards.md`, both `code-scanner` definitions, `CLAUDE.md`, `AGENTS.md`, `context/specs/spec-roadmap.md`.

## 8. Interface Contracts

Final verification commands (PowerShell, from a fresh clone):

```
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m mypy src
```

## 9. Edge Cases and Error Handling

- A gate fails on the fresh clone but not locally (a missing dependency pin or an ignored file): fix the cause in this task and rerun the fresh-clone check from the start.
- Symlink tests skip on the fresh clone: acceptable only if the README records when they were last run elsewhere.
- Documents that disagree: the code and `project-overview.md` win; fix the other document.
- The hook that warns about a missing graphify graph: unrelated to this spec; resolve it according to the user's earlier decision.

## 10. Open Questions and Assumptions

- **Assumption**: updating the agent configuration (requirement 8) belongs in this spec although the source files do not mention it, because stale rules would mislead future work.
- **Open**: whether the live transcripts (spec 22) are committed or kept local, given they contain provider output; they contain only sample data, so committing is the default.
- **Open**: whether to tag a release or leave the work on the main branch.

## 11. Milestones

1. **M1** (2 h): README notes, setup, usage, limits.
2. **M2** (2 h): sync `project-overview.md`, `project-structure.md`, `code-build.md`, `coding-standards.md`.
3. **M3** (2 h): rewrite the condensed rules and both `code-scanner` definitions.
4. **M4** (1.5 h): `CLAUDE.md`, `AGENTS.md`, tracker files, roadmap housekeeping, fresh-clone run and hygiene check.
