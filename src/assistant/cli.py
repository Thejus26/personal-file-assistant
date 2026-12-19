"""Command-line entry point for the personal file assistant."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from assistant.agent import SYSTEM_PROMPT, Agent
from assistant.config import Settings, load_settings
from assistant.errors import (
    ConfigError,
    LLMError,
    LLMTimeoutError,
    MaxIterationsError,
    RateLimitError,
)
from assistant.llm import LLMClient, build_llm_client
from assistant.tools import ConfirmRename, build_default_registry

EXIT_OK = 0
EXIT_LLM_ERROR = 1
EXIT_USAGE = 2
EXIT_CONFIG = 3
EXIT_MAX_STEPS = 4
EXIT_INTERRUPTED = 130

_EXIT_COMMANDS = frozenset({"exit", "quit"})
_YES_ANSWERS = frozenset({"y", "yes"})


def _configure_console_encoding() -> None:
    """Use replacement characters on streams that cannot encode all Unicode output."""
    # Guarded because test capture streams (for example pytest capsys) may lack reconfigure.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(errors="replace")


def _build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="assistant",
        description="List, read, summarize, and rename files inside a sandboxed folder.",
    )
    parser.add_argument(
        "request",
        nargs="?",
        default=None,
        help="Single request to run; omit to start interactive mode.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="Increase log verbosity (-v for INFO, -vv for DEBUG).",
    )
    return parser


def _configure_logging(verbosity: int) -> None:
    """Configure root logging to stderr with force=True so tests can reconfigure."""
    if verbosity >= 2:
        level = logging.DEBUG
    elif verbosity == 1:
        level = logging.INFO
    else:
        level = logging.WARNING

    logging.basicConfig(
        level=level,
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
        force=True,
    )


def _print_error(message: str) -> None:
    """Write one error line to stderr."""
    print(message, file=sys.stderr)


def _format_llm_error(exc: LLMError) -> str:
    """Map an LLMError to a fixed user-facing message without provider details."""
    if isinstance(exc, LLMTimeoutError):
        return "Error: the model API timed out"
    if isinstance(exc, RateLimitError):
        return "Error: the model API rate limit was reached"
    return "Error: could not reach the model API"


def _make_confirm_rename(input_fn: Callable[[str], str]) -> ConfirmRename:
    """Build the rename confirmation callback closed over the given input function."""

    def confirm_rename(old: str, new: str) -> bool:
        try:
            answer = input_fn(f"Rename '{old}' to '{new}'? [y/N] ")
        except EOFError:
            return False
        return answer.strip().lower() in _YES_ANSWERS

    return confirm_rename


def _run_interactive(
    agent: Agent,
    sandbox_root: Path,
    input_fn: Callable[[str], str],
) -> int:
    """Run the interactive prompt loop until exit, quit, or EOF."""
    print(f"Personal file assistant (sandbox: {sandbox_root})")
    print("Type 'exit' or 'quit' to leave.")

    while True:
        try:
            line = input_fn("> ")
        except EOFError:
            return EXIT_OK

        text = line.strip()
        if not text:
            continue
        if text.lower() in _EXIT_COMMANDS:
            return EXIT_OK

        try:
            answer = agent.run(text)
        except LLMError as exc:
            _print_error(_format_llm_error(exc))
        except MaxIterationsError as exc:
            _print_error(f"Error: the assistant used all {exc.iterations} steps without finishing")
            agent.reset()
        else:
            print(answer)


def main(
    argv: Sequence[str] | None = None,
    *,
    input_fn: Callable[[str], str] = input,
    client_factory: Callable[[Settings], LLMClient] = build_llm_client,
) -> int:
    """Run the assistant CLI and return a process exit code."""
    _configure_console_encoding()

    try:
        parser = _build_parser()
        # argparse calls sys.exit() on usage errors and --help; convert to an int return so
        # callers and tests never need to catch SystemExit.
        try:
            args = parser.parse_args(argv)
            if args.request is not None and not args.request.strip():
                parser.error("request must not be empty")
        except SystemExit as exc:
            return exc.code if isinstance(exc.code, int) else EXIT_USAGE

        _configure_logging(args.verbose)

        try:
            settings = load_settings()
            confirm_rename = _make_confirm_rename(input_fn)
            registry = build_default_registry(settings, confirm_rename)
            client = client_factory(settings)
        except ConfigError as exc:
            _print_error(f"Error: {exc}")
            return EXIT_CONFIG

        agent = Agent(
            client,
            registry,
            system_prompt=SYSTEM_PROMPT,
            max_iterations=settings.max_iterations,
            max_observation_chars=settings.max_observation_chars,
        )

        if args.request is not None:
            try:
                answer = agent.run(args.request)
            except LLMError as exc:
                _print_error(_format_llm_error(exc))
                return EXIT_LLM_ERROR
            except MaxIterationsError as exc:
                _print_error(
                    f"Error: the assistant used all {exc.iterations} steps without finishing"
                )
                return EXIT_MAX_STEPS
            print(answer)
            return EXIT_OK

        return _run_interactive(agent, settings.sandbox_root, input_fn)
    except KeyboardInterrupt:
        _print_error("Interrupted.")
        return EXIT_INTERRUPTED
