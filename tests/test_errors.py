"""Tests for the typed exception hierarchy in assistant.errors."""

import ast
import copy
import pickle
from pathlib import Path

import pytest

from assistant import errors
from assistant.errors import (
    APIError,
    AssistantError,
    ConfigError,
    InvalidArgumentsError,
    LLMError,
    LLMTimeoutError,
    MaxIterationsError,
    RateLimitError,
    SandboxError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)

ALL_ERROR_CLASSES: list[type[AssistantError]] = [
    AssistantError,
    ToolError,
    UnknownToolError,
    InvalidArgumentsError,
    ToolExecutionError,
    SandboxError,
    LLMError,
    APIError,
    RateLimitError,
    LLMTimeoutError,
    MaxIterationsError,
    ConfigError,
]


@pytest.mark.parametrize("exc_cls", ALL_ERROR_CLASSES)
def test_all_errors_subclass_assistant_error_and_have_docstrings(
    exc_cls: type[AssistantError],
) -> None:
    """Every error class subclasses AssistantError and has a non-empty docstring."""
    assert issubclass(exc_cls, AssistantError)
    assert exc_cls.__doc__ is not None
    assert exc_cls.__doc__.strip() != ""


@pytest.mark.parametrize(
    ("exc_cls", "parent_cls"),
    [
        (UnknownToolError, ToolError),
        (InvalidArgumentsError, ToolError),
        (ToolExecutionError, ToolError),
        (SandboxError, ToolError),
        (APIError, LLMError),
        (RateLimitError, LLMError),
        (LLMTimeoutError, LLMError),
        (MaxIterationsError, AssistantError),
        (ConfigError, AssistantError),
    ],
)
def test_error_hierarchy_parents(
    exc_cls: type[AssistantError],
    parent_cls: type[AssistantError],
) -> None:
    """Each error has exactly its documented parent, so the tree has no extra branches."""
    assert exc_cls.__bases__ == (parent_cls,)


@pytest.mark.parametrize(
    ("exc_cls", "not_parent"),
    [
        (ConfigError, ToolError),
        (ConfigError, LLMError),
        (MaxIterationsError, ToolError),
        (MaxIterationsError, LLMError),
        (LLMError, ToolError),
        (ToolError, LLMError),
    ],
)
def test_branches_are_disjoint(
    exc_cls: type[AssistantError],
    not_parent: type[AssistantError],
) -> None:
    """One `except ToolError` or `except LLMError` must not catch unrelated errors."""
    assert not issubclass(exc_cls, not_parent)


def test_errors_module_imports_nothing_from_the_package() -> None:
    """errors.py is the foundation module and must not import from `assistant`."""
    source = Path(errors.__file__).read_text(encoding="utf-8")
    imported: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.append(("." * node.level) + (node.module or ""))
    assert not [
        name for name in imported if name.startswith(".") or name.split(".")[0] == "assistant"
    ]


def test_max_iterations_error_stores_iterations() -> None:
    """MaxIterationsError stores the iteration count on .iterations."""
    err = MaxIterationsError(5)
    assert err.iterations == 5
    assert "5" in str(err)


@pytest.mark.parametrize("exc_cls", ALL_ERROR_CLASSES)
def test_cause_is_preserved(exc_cls: type[AssistantError]) -> None:
    """Raising with `from exc` keeps __cause__ for every class (requirement 4)."""
    root = ValueError("underlying failure")
    err = MaxIterationsError(3) if exc_cls is MaxIterationsError else exc_cls("msg")
    with pytest.raises(exc_cls) as exc_info:
        raise err from root
    assert exc_info.value.__cause__ is root


@pytest.mark.parametrize("clone", [copy.copy, lambda e: pickle.loads(pickle.dumps(e))])  # noqa: S301
def test_max_iterations_error_survives_copy_and_pickle(clone) -> None:  # type: ignore[no-untyped-def]
    """Copying or pickling keeps `iterations` an int and the message single-wrapped."""
    original = MaxIterationsError(5)
    cloned = clone(original)
    assert isinstance(cloned, MaxIterationsError)
    assert cloned.iterations == 5
    assert str(cloned) == str(original)
