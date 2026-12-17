# AI Interaction Guidelines: ReAct Research Agent (Python)

## Communication

- Be concise, direct, and explain concepts simply (like I'm 15) using intuitive, real-world analogies and plain English.
- **Local Toolchain Note**: All Python runs through the project's `.venv` (see [`code-build.md`](code-build.md)). Never use the global `python`, `pip` or `pytest`; the only global use is `python -m venv .venv` to create the environment.
- Explain non-obvious design decisions clearly. This is a learning project, so say *why*, not just *what*.
- Ask before large refactors or architectural changes.
- Don't add features or dependencies not in the project scope ([`project-overview.md`](project-overview.md)). No agent frameworks (LangGraph, CrewAI, etc.).
- Never delete files without explicit confirmation.

---

## Workflow

This is the standard workflow used for every feature, tool, or bug fix:

1. **Document** - Document the feature/task in `context/current-feature.md`.
2. **Branch** - Create a new git branch for the feature/fix (e.g., `feature/[feature-name]` or `fix/[fix-name]`).
3. **Implement** - Implement the feature/fix adhering to [`coding-standards.md`](coding-standards.md) and the module boundaries in [`project-structure.md`](project-structure.md).
4. **Verify** - Run the quality gates through `.venv`: `pytest`, `ruff check`, `ruff format --check`, `mypy src`. Tests use a fake LLM client and never call a real API.
5. **Iterate** - Refine logic, error messages, and tool descriptions as needed.
6. **Commit** - Only after the code is verified and the gates pass.
7. **Merge** - Merge into `main`.
8. **Delete Branch** - Clean up the feature branch once merged.
9. **Review** - Review generated code periodically and on demand.
10. **Update Tracker** - Mark as completed in `context/current-feature.md` and add an entry to history.
11. **Learn** - Add what failed and what you learned to the project `README.md` ("Notes" section).

> Do NOT commit without permission and until the verification criteria pass. If tests or lint checks fail, resolve the issues first.

---

## Branching

- Create a new branch for every feature or fix.
- Name branches following the pattern:
  - `feature/[feature-name]` (e.g., `feature/agent-loop`, `feature/fetch-tool`)
  - `fix/[fix-name]` (e.g., `fix/tool-result-missing-id`, `fix/max-iterations-off-by-one`)
  - `refactor/[module-name]` (e.g., `refactor/tool-registry`)
- Ask to delete the branch once merged into `main`.
- The enclosing git repository may be rooted above this folder. Always stage explicit paths inside this project; never `git add .` or `git add -A` from a parent directory.

---

## Commits

- Ask before committing (do not auto-commit).
- Use Conventional Commits format (`feat:`, `fix:`, `docs:`, `style:`, `refactor:`, `test:`, `chore:`).
  - Example: `feat(tools): add fetch tool with SSRF url guard`
  - Example: `fix(agent): append tool result before next model call`
  - Example: `test(agent): cover max-iterations guard`
- Keep commits atomic and focused (one logical change per commit).
- Never include AI attribution watermarks in commit messages.
- Never commit `.env`, `.venv/`, caches, or API keys.

---

## When Stuck

- If something is not resolving after 2–3 attempts, stop and explain the issue clearly.
- Avoid trial-and-error guessing with the provider's message and tool-result format. Read the official docs (use `/research`) and compare against the exact request/response in the error.
- Ask for clarification if the provider, model, or tool behavior is ambiguous.

---

## Code Changes

- Make minimal, targeted changes to accomplish the task.
- Do not refactor unrelated modules unless explicitly asked.
- Avoid unnecessary dependencies. Every package added to `requirements.txt` needs a reason.
- Maintain the module boundaries and naming conventions in [`project-structure.md`](project-structure.md).

---

## Code Review & Quality Checklist

Review code periodically against [`coding-standards.md`](coding-standards.md), specifically ensuring:

- **Agent-Loop Correctness**:
  - The loop is bounded by `MAX_ITERATIONS` and ends cleanly on a final answer.
  - Every tool request has a matching tool result in the history, in the right order.
- **Tool Safety**:
  - No `eval`, `exec`, `os.system`, `shell=True`, `pickle.loads` or `yaml.load` on model-controlled input.
  - Tool arguments are validated against the tool's JSON schema before execution.
  - Every network call has a timeout.
- **Error Architecture**:
  - Exceptions come from the `AssistantError` hierarchy. No bare `except:`, no silent `except Exception: pass`.
  - Tool failures are returned to the model as a tool result instead of crashing the loop.
- **Secrets & Privacy**:
  - API keys come from `.env`, never from source, logs, tests, or commits.
- **Logging**:
  - `logging` module with tool name and latency. `print()` only in `cli.py`.
- **Tests**:
  - Offline, fake LLM client, failure paths covered.
