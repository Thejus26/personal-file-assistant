# 19. CLI

- **Roadmap source**: `spec-roadmap.md`, Sprint 5 > Task 5.2 (subtasks 5.2.1 to 5.2.5)
- **Branch**: `feature/cli`
- **Estimate**: 7.5 h
- **Status**: Not started

## 1. Overview

The user-facing entry point, `python -m assistant`. It reads a request (from the command line or an interactive prompt), builds the settings, registry, LLM client and agent, prints the answer, asks the user to confirm renames, configures logging, and turns every expected failure into a clear message and exit code.

Business value: the first point where the assistant can be used. It is also the only place that prints or prompts, so it owns the human-in-the-loop safeguard for renames.

Relation to the roadmap: second task of Sprint 5. Depends on almost everything before it.

## 2. Goals and Non-Goals

**Goals**
- Single-request mode and an interactive mode (the interactive mode is inferred; the sources do not say).
- Rename confirmation prompt.
- Logging setup in one place.
- Clean error messages and stable exit codes.

**Non-goals**
- A GUI or web interface.
- Selecting a different sandbox on the command line (the sandbox is only set by `SANDBOX_DIR`).
- Saving transcripts from within the program.

## 3. Functional Requirements

1. `cli.py` defines `main(argv: Sequence[str] | None = None, *, input_fn: Callable[[str], str] = input, client_factory: Callable[[Settings], LLMClient] = build_llm_client) -> int`. `__main__.py` calls `sys.exit(main())`.
2. Arguments (`argparse`): an optional positional `request` (one string); `-v` / `--verbose`, repeatable (none: `WARNING`; `-v`: `INFO`; `-vv`: `DEBUG`).
3. Startup order: parse arguments; configure logging (to `stderr`, format `%(levelname)s %(name)s: %(message)s`); `load_settings()`; build the registry with `build_default_registry(settings, confirm_rename)`; build the LLM client with `client_factory(settings)`; build `Agent(..., system_prompt=SYSTEM_PROMPT, max_iterations=settings.max_iterations, max_observation_chars=settings.max_observation_chars)`.
4. With a `request` argument: run it once, print the final answer to `stdout`, return 0.
5. Without a `request`: interactive mode. Print a banner with the sandbox folder to `stdout`. Loop: prompt `> `, read a line with `input_fn`; an empty line is ignored; `exit`, `quit` or end of input (`EOFError`) ends the loop with exit code 0; any other line is passed to `agent.run` and the answer printed. The history is kept between lines.
6. After a `MaxIterationsError` in interactive mode, print the message and call `agent.reset()` before the next prompt. After an `LLMError`, print the message and continue (the agent has already restored its history).
7. `confirm_rename(old: str, new: str) -> bool` prints `Rename '<old>' to '<new>'? [y/N] ` through `input_fn`; returns `True` only for `y` or `yes` (case-insensitive, trimmed); `EOFError` returns `False`. If the rename decision in spec 11 is "no confirmation", this function is not passed to the registry.
8. Exit codes: 0 success; 1 `LLMError`; 2 usage error (argparse default); 3 `ConfigError`; 4 `MaxIterationsError` (single-request mode).
9. Error messages go to `stderr`, fixed wording, one line: `Error: the model API timed out`, `Error: the model API rate limit was reached`, `Error: could not reach the model API`, `Error: <ConfigError message>`, `Error: the assistant used all <n> steps without finishing`. No traceback, no key, no header, no absolute path other than the sandbox folder the user configured.
10. `KeyboardInterrupt` ends the program with exit code 130 and the message `Interrupted.`; the agent state is discarded.
11. `print` is used only in `cli.py`; logging is configured only in `cli.py` (the ruff `T201` exemption applies to this file only).
12. `tests/test_cli.py` uses `FakeLLM` through `client_factory`, a temporary `.env`-free environment (monkeypatched variables) and `capsys` and covers: single request success; each exit code; `-v` and `-vv` set the root level; interactive mode with two requests then `exit`; interactive mode ending on EOF; an empty line ignored; confirmation yes, no, empty answer and EOF; no traceback text in `stderr` for any error; the API key never printed; missing `LLM_API_KEY` gives exit 3 with the variable name only.

## 4. Non-Functional Requirements

- **Safety**: renaming never happens without the prompt in the CLI (under the assumed decision).
- **Responsiveness**: startup (excluding network) completes in under 500 ms.
- **Privacy**: `stderr` and `stdout` never contain the API key or request data; the banner shows the sandbox path to the user only.
- **Usability**: every failure names what went wrong in one line and, where useful, what to do (for example "set LLM_API_KEY in .env").

## 5. User Stories

**US-1: One-off request**
- Given a valid `.env` and a sandbox
- When the user runs `python -m assistant "Summarize notes.txt"`
- Then the summary is printed and the exit code is 0.

**US-2: Confirmation**
- Given the model wants to rename `notes.txt`
- When the prompt `Rename 'notes.txt' to 'notes-summary.txt'? [y/N]` appears and the user presses Enter
- Then the file keeps its name and the model is told the user declined.

**US-3: Bad configuration**
- Given `SANDBOX_DIR` points at a missing folder
- When the program starts
- Then it prints one error line and exits with 3, without a traceback.

**US-4: Conversation**
- Given interactive mode
- When the user asks to list files and then to read the second one
- Then the second answer uses the context of the first.

## 6. Dependencies

- Specs 02, 12, 13, 14, 15, 16, 17, 18.
- Libraries: standard library (`argparse`, `logging`, `sys`).

## 7. Data Model and Key Entities

None persisted. Exit-code constants: `EXIT_OK = 0`, `EXIT_LLM_ERROR = 1`, `EXIT_USAGE = 2`, `EXIT_CONFIG = 3`, `EXIT_MAX_STEPS = 4`, `EXIT_INTERRUPTED = 130`.

## 8. Interface Contracts

| Invocation | Behavior |
|---|---|
| `python -m assistant "text"` | single request, answer on `stdout` |
| `python -m assistant` | interactive prompt |
| `python -m assistant -v "text"` | also logs `INFO` lines to `stderr` |
| `python -m assistant -vv "text"` | `DEBUG` lines |

Exit codes as in requirement 8.

## 9. Edge Cases and Error Handling

- Request text that is only whitespace: treated like an empty line (interactive) or a usage error with exit 2 (single mode).
- Output encoding problems on Windows consoles (characters the console cannot show): printing uses `errors="replace"` semantics so the program does not crash.
- Very long answers: printed in full.
- `input_fn` raising other exceptions: not caught (tests only use `EOFError`).
- A rename confirmation requested during a non-interactive run (input closed): `EOFError` means decline.
- Two logging configurations in one process (tests): `basicConfig(force=True)` so tests can reconfigure.

## 10. Open Questions and Assumptions

- **Assumption**: confirmation is required (see spec 11); the flag to skip it is deliberately not provided.
- **Assumption**: interactive mode and the `-v` flags are additions; the sources only say "CLI" implicitly through `cli.py`.
- **Open**: whether to show each tool call to the user as it happens (a `--trace` style output); the sources for this project do not ask for a trace, so only logging exists.

## 11. Milestones

1. **M1** (2 h): argument parsing, wiring, single-request mode.
2. **M2** (1 h): logging setup.
3. **M3** (1.5 h): error and exit-code mapping.
4. **M4** (1.5 h): confirmation prompt.
5. **M5** (1.5 h): interactive mode, `__main__.py`, tests.
