"""Tool registry: schema validation, safe dispatch, and typed error mapping.

Decision (M1): Uses ``jsonschema`` (``Draft202012Validator``) rather than
``pydantic`` because tool schemas are already JSON Schemas sent to the LLM,
keeping a single source of truth without duplicating model definitions.

Note: ``format`` keywords in a tool schema are not enforced (no format checker is
configured), so tool authors should express constraints with ``type``, ``enum``,
``minLength``/``maxLength`` and ``pattern`` instead.
"""

from __future__ import annotations

import copy
import logging
import time
import unicodedata
from collections.abc import Callable
from typing import Any

import jsonschema
from jsonschema import Draft202012Validator, ValidationError

from assistant.errors import (
    InvalidArgumentsError,
    ToolError,
    ToolExecutionError,
    UnknownToolError,
)
from assistant.models import ToolSchema

logger = logging.getLogger(__name__)

ToolFunction = Callable[[dict[str, Any]], str]

_MAX_LABEL_LEN = 64
_MAX_PATH_LEN = 128
_UNKNOWN_KEY = "<key>"


def _sanitize_label(value: str) -> str:
    """Remove invisible and control characters, then bound the length.

    Drops every Unicode "other" category character (``Cc``, ``Cf``, ``Cs``, ``Co``, ``Cn``:
    control, bidi overrides, zero-width, BOM) plus the line and paragraph separators
    U+2028 and U+2029 (categories ``Zl`` and ``Zp``), so text can't hide or reorder itself
    in a log line or an observation.
    """
    cleaned = "".join(
        ch
        for ch in value
        if not (
            unicodedata.category(ch).startswith("C") or unicodedata.category(ch) in ("Zl", "Zp")
        )
    )
    return cleaned[:_MAX_LABEL_LEN]


def _safe_path(parameters: dict[str, Any], error: ValidationError) -> str:
    """Render an error's path using only schema-declared names, list indexes and ``<key>``.

    A key the model chose (for example under ``additionalProperties: {schema}``) is
    model-controlled text, so it is never echoed: any segment that is not a declared
    ``properties`` name at that level becomes ``<key>``.
    """
    parts: list[str] = []
    node: Any = parameters
    for segment in error.absolute_path:
        if isinstance(segment, int):
            parts.append(str(segment))
            items = node.get("items") if isinstance(node, dict) else None
            node = items if isinstance(items, dict) else None
            continue
        props = node.get("properties") if isinstance(node, dict) else None
        if isinstance(props, dict) and segment in props:
            parts.append(_sanitize_label(str(segment)))
            node = props[segment]
        else:
            parts.append(_UNKNOWN_KEY)
            node = None
    return ".".join(parts)[:_MAX_PATH_LEN]


def _describe_type(expected: object) -> str:
    """Format a schema ``type`` value (a string or a list of strings) for a message."""
    if isinstance(expected, list):
        return " or ".join(str(item) for item in expected)
    return str(expected)


def _format_validation_error(
    tool_name: str, parameters: dict[str, Any], error: ValidationError
) -> str:
    """Build a deterministic validation error message without echoing values."""
    path = _safe_path(parameters, error)
    prefix = f"invalid arguments for '{tool_name}': "

    if error.validator == "required" and isinstance(error.validator_value, list):
        instance = error.instance if isinstance(error.instance, dict) else {}
        missing = [k for k in error.validator_value if k not in instance]
        if missing:
            key = _sanitize_label(str(missing[0]))
            loc = f"{path}." if path else ""
            return f"{prefix}'{loc}{key}' is a required property"
        return f"{prefix}missing required property"

    if error.validator == "additionalProperties":
        if path:
            return f"{prefix}unexpected property at '{path}'"
        return f"{prefix}unexpected property"

    if error.validator == "type":
        expected = _describe_type(error.validator_value)
        if path:
            return f"{prefix}'{path}' must be of type {expected}"
        return f"{prefix}must be of type {expected}"

    if path:
        return f"{prefix}'{path}' failed '{error.validator}'"
    return f"{prefix}failed '{error.validator}'"


class ToolRegistry:
    """Registry mapping tool names to their JSON schemas and callables."""

    def __init__(self) -> None:
        self._entries: dict[str, tuple[ToolSchema, ToolFunction, Draft202012Validator]] = {}

    def register(self, schema: ToolSchema, function: ToolFunction) -> None:
        """Register a tool after validating its schema.

        The registry keeps its own deep copy of ``schema.parameters``, so later changes to
        the caller's dict cannot weaken validation of an already registered tool.
        """
        if schema.name in self._entries:
            raise ValueError(f"tool '{schema.name}' is already registered")
        parameters = copy.deepcopy(schema.parameters)
        if parameters.get("type") != "object":
            raise ValueError(f"tool '{schema.name}' parameters must have type 'object'")
        try:
            Draft202012Validator.check_schema(parameters)
        except jsonschema.SchemaError as exc:
            raise ValueError(f"invalid schema for tool '{schema.name}': {exc.message}") from exc

        stored = ToolSchema(name=schema.name, description=schema.description, parameters=parameters)
        self._entries[schema.name] = (stored, function, Draft202012Validator(parameters))

    def schemas(self) -> tuple[ToolSchema, ...]:
        """Return copies of the registered tool schemas in registration order."""
        return tuple(
            ToolSchema(
                name=entry[0].name,
                description=entry[0].description,
                parameters=copy.deepcopy(entry[0].parameters),
            )
            for entry in self._entries.values()
        )

    def names(self) -> tuple[str, ...]:
        """Return registered tool names in registration order."""
        return tuple(self._entries.keys())

    def execute(self, name: str, arguments: object) -> str:
        """Validate arguments, invoke the tool, and return its text result.

        Logs one DEBUG line per call (tool name, outcome and duration; never arguments).
        """
        start = time.perf_counter()
        outcome = "error"
        try:
            result = self._dispatch(name, arguments)
            outcome = "ok"
            return result
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            label = _sanitize_label(name) if isinstance(name, str) else "<non-string>"
            logger.debug("tool=%s outcome=%s duration_ms=%.3f", label, outcome, duration_ms)

    def _dispatch(self, name: str, arguments: object) -> str:
        if not isinstance(name, str):
            raise UnknownToolError("unknown tool")
        if name not in self._entries:
            raise UnknownToolError(f"unknown tool '{_sanitize_label(name)}'")
        if not isinstance(arguments, dict):
            raise InvalidArgumentsError("arguments must be a JSON object")

        schema, function, validator = self._entries[name]

        try:
            errors = sorted(
                validator.iter_errors(arguments),
                key=lambda e: [str(p) for p in e.absolute_path],
            )
        except Exception as exc:
            raise ToolExecutionError(f"tool '{name}' failed ({type(exc).__name__})") from exc

        if errors:
            raise InvalidArgumentsError(
                _format_validation_error(name, schema.parameters, errors[0])
            )

        try:
            result = function(dict(arguments))
        except ToolError:
            raise
        except Exception as exc:
            raise ToolExecutionError(f"tool '{name}' failed ({type(exc).__name__})") from exc

        if not isinstance(result, str):
            raise ToolExecutionError(f"tool '{name}' returned a non-text result")

        return result
