"""Tests for src/assistant/models.py."""

from __future__ import annotations

import ast
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from assistant.models import (
    LLMResponse,
    Message,
    ToolRequest,
    ToolResult,
    ToolSchema,
)


def test_models_are_frozen() -> None:
    req = ToolRequest(id="call_1", name="list_files", arguments={"path": "."})
    res = ToolResult(tool_call_id="call_1", content="ok")
    schema = ToolSchema(name="list_files", description="List files", parameters={})
    msg = Message.user("hello")
    resp = LLMResponse(text="hi")

    with pytest.raises(FrozenInstanceError):
        req.id = "call_2"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        res.content = "changed"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        schema.name = "other"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        msg.content = "bye"  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        resp.text = "bye"  # type: ignore[misc]


def test_message_user_rejects_empty() -> None:
    with pytest.raises(ValueError, match="content must not be empty"):
        Message.user("")


def test_message_assistant_empty_text_rules() -> None:
    with pytest.raises(ValueError, match="content must not be empty"):
        Message.assistant("")

    req = ToolRequest(id="call_1", name="list_files", arguments={})
    msg = Message.assistant("", tool_requests=(req,))
    assert msg.role == "assistant"
    assert msg.content == ""
    assert msg.tool_requests == (req,)


def test_message_tool_sets_fields() -> None:
    result = ToolResult(tool_call_id="call_1", content="file.txt", is_error=False)
    msg = Message.tool(result)
    assert msg.role == "tool"
    assert msg.content == "file.txt"
    assert msg.tool_call_id == "call_1"


def test_tool_request_rejects_empty_id() -> None:
    with pytest.raises(ValueError, match="id must not be empty"):
        ToolRequest(id="", name="list_files", arguments={})


def test_tool_schema_rejects_empty_name() -> None:
    with pytest.raises(ValueError, match="name must not be empty"):
        ToolSchema(name="", description="desc", parameters={})


def test_message_user_and_assistant_set_role_and_content() -> None:
    user = Message.user("hello")
    assert (user.role, user.content, user.tool_requests, user.tool_call_id) == (
        "user",
        "hello",
        (),
        None,
    )

    assistant = Message.assistant("hi there")
    assert (assistant.role, assistant.content, assistant.tool_requests) == (
        "assistant",
        "hi there",
        (),
    )
    assert assistant.tool_call_id is None


def test_llm_response_is_final() -> None:
    assert LLMResponse(text="done").is_final is True
    req = ToolRequest(id="call_1", name="read_file", arguments={"path": "a.txt"})
    assert LLMResponse(text="", tool_requests=(req,)).is_final is False


def test_tool_request_equality_and_str_arguments() -> None:
    req1 = ToolRequest(id="call_1", name="read_file", arguments={"path": "a.txt"})
    req2 = ToolRequest(id="call_1", name="read_file", arguments={"path": "a.txt"})
    assert req1 == req2

    raw_req = ToolRequest(id="call_2", name="read_file", arguments="not-json")
    assert raw_req.arguments == "not-json"


def _imported_top_level_modules(source: str) -> list[str]:
    """Return top-level module names imported by `source`; relative imports show as '.'."""
    modules: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.extend(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.append("." if node.level > 0 else (node.module or "").split(".")[0])
    return modules


def test_import_scanner_flags_relative_and_third_party_imports() -> None:
    assert _imported_top_level_modules("from .errors import X") == ["."]
    assert _imported_top_level_modules("from . import errors") == ["."]
    assert _imported_top_level_modules("import pydantic") == ["pydantic"]
    assert _imported_top_level_modules("from assistant.errors import X") == ["assistant"]


def test_models_imports_only_the_standard_library() -> None:
    # Why: models.py sits at the bottom of the import graph, so it must not depend on
    # any other package module or on third-party code.
    models_path = Path(__file__).resolve().parent.parent / "src" / "assistant" / "models.py"
    modules = _imported_top_level_modules(models_path.read_text(encoding="utf-8"))
    assert modules, "expected models.py to import something (dataclasses, typing)"
    not_stdlib = [m for m in modules if m not in sys.stdlib_module_names]
    assert not_stdlib == [], f"models.py must be stdlib only, found: {not_stdlib}"
