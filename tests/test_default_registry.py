"""Tests for build_default_registry and least-privilege static guards."""

import ast
import io
import re
import sys
import time
import tokenize
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from assistant.config import Settings, load_settings
from assistant.tools import ConfirmRename, build_default_registry
from tests.conftest import Sandbox

SRC_ASSISTANT_DIR = Path(__file__).resolve().parents[1] / "src" / "assistant"
TOOLS_INIT = SRC_ASSISTANT_DIR / "tools" / "__init__.py"

# The tool set is closed. Each pattern below is searched in the source text with comments
# removed. Adding a capability means editing the spec and this test, never just the code.
FORBIDDEN: tuple[str, ...] = (
    "os.remove",  # deletes files
    "os.unlink",  # deletes files
    ".unlink(",  # Path.unlink deletes files
    "os.rmdir",  # deletes directories
    ".rmdir(",  # Path.rmdir deletes directories
    "shutil.rmtree",  # recursive directory deletion
    "shutil.move",  # moves files or directories (may leave the sandbox)
    "Path.replace",  # silently overwrites the destination
    ".write_text(",  # writes files
    ".write_bytes(",  # writes files
    "os.system",  # arbitrary shell execution
    "subprocess",  # arbitrary process execution
    "eval(",  # arbitrary code execution
    "exec(",  # arbitrary code execution
)

# Names that must not be imported from these modules, or reached through an alias of them
# (`from os import remove`, `import os as o; o.remove(...)`, `getattr(os, "remove")`).
FORBIDDEN_MODULE_ATTRS: dict[str, frozenset[str]] = {
    "os": frozenset({"remove", "unlink", "rmdir", "system"}),
    "shutil": frozenset({"rmtree", "move"}),
}

# open() modes that write, append, create or update. Any of these characters in the mode
# string is a hit, which covers "w", "a", "x", "r+", "wb", "ab", "w+", "rb+", "xb" and so on.
WRITE_MODE_CHARS = frozenset("wax+")

TOOL_NAME_FORBIDDEN_VERBS = ("delete", "remove", "write", "create", "exec", "run", "move")

# Modules `tools/__init__.py` may import (spec 12, requirement 5), plus the standard library.
ALLOWED_TOOLS_INIT_IMPORTS = frozenset(
    {
        "assistant.config",
        "assistant.models",
        "assistant.tools.registry",
        "assistant.tools.list_files",
        "assistant.tools.read_file",
        "assistant.tools.rename_file",
    }
)


def _strip_comments(source: str) -> str:
    """Remove comment text using the tokenizer, so a '#' inside a string is kept."""
    lines = source.splitlines()
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.COMMENT:
            (row, col), (_, end_col) = tok.start, tok.end
            lines[row - 1] = lines[row - 1][:col] + lines[row - 1][end_col:]
    return "\n".join(lines)


def _token_pattern(token: str) -> re.Pattern[str]:
    """Match a forbidden token, but not inside a longer name (`retrieval(` is not `eval(`)."""
    prefix = r"(?<!\w)" if token[0].isalnum() else ""
    return re.compile(prefix + re.escape(token))


_TOKEN_PATTERNS = {token: _token_pattern(token) for token in FORBIDDEN}


def _is_write_mode(node: ast.expr) -> bool:
    """True when a mode argument writes, or cannot be read from the source (not a literal)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return bool(WRITE_MODE_CHARS & set(node.value))
    return True


def _open_mode_node(call: ast.Call) -> ast.expr | None:
    """Return the mode argument of an open() or Path.open() call, or None when absent."""
    func = call.func
    is_name_open = isinstance(func, ast.Name) and func.id == "open"
    is_attr_open = isinstance(func, ast.Attribute) and func.attr == "open"
    if not (is_name_open or is_attr_open):
        return None  # not an open() call, so a `mode=` keyword here means something else
    for keyword in call.keywords:
        if keyword.arg == "mode":
            return keyword.value
    if is_name_open:
        return call.args[1] if len(call.args) > 1 else None
    # Path.open(mode) takes the mode first; io.open(file, mode) takes it second.
    if len(call.args) == 1:
        return call.args[0]
    return call.args[1] if len(call.args) > 1 else None


def _scan_ast(tree: ast.AST) -> list[str]:
    """Find write-mode open() calls and forbidden os/shutil functions reached by name."""
    hits: list[str] = []
    aliases: dict[str, str] = {}  # local name -> module, e.g. {"o": "os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in FORBIDDEN_MODULE_ATTRS:
                    aliases[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module in FORBIDDEN_MODULE_ATTRS:
            for alias in node.names:
                if alias.name in FORBIDDEN_MODULE_ATTRS[node.module]:
                    hits.append(f"from {node.module} import {alias.name}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            module = aliases.get(node.value.id)
            if module and node.attr in FORBIDDEN_MODULE_ATTRS[module]:
                hits.append(f"{module}.{node.attr}")
        elif isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Name)
                and func.id == "getattr"
                and len(node.args) >= 2
                and isinstance(node.args[0], ast.Name)
                and node.args[0].id in aliases
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value in FORBIDDEN_MODULE_ATTRS[aliases[node.args[0].id]]
            ):
                hits.append(f"getattr({aliases[node.args[0].id]}, {node.args[1].value!r})")
            mode = _open_mode_node(node)
            if mode is not None and _is_write_mode(mode):
                hits.append("open(<write-mode>)")
    return hits


def _scan_source(source: str) -> list[str]:
    """Return every forbidden pattern found in the source, ignoring comments."""
    try:
        cleaned = _strip_comments(source)
        tree = ast.parse(source)
    except (tokenize.TokenError, SyntaxError):
        return ["unparseable-source"]
    hits = [token for token, pattern in _TOKEN_PATTERNS.items() if pattern.search(cleaned)]
    for hit in _scan_ast(tree):
        if hit not in hits:
            hits.append(hit)
    return hits


def _make_settings(sandbox: Sandbox, **overrides: str) -> Settings:
    env = {
        "LLM_API_KEY": "test-key-not-real",
        "MODEL_NAME": "test-model",
        "SANDBOX_DIR": str(sandbox.root),
        **overrides,
    }
    return load_settings(env)


# --- wiring ---------------------------------------------------------------------------------


def test_registered_tool_names_and_order(sandbox: Sandbox) -> None:
    registry = build_default_registry(_make_settings(sandbox))
    assert registry.names() == ("list_files", "read_file", "rename_file")


def test_registered_schemas_are_valid_and_strict(sandbox: Sandbox) -> None:
    registry = build_default_registry(_make_settings(sandbox))
    for schema in registry.schemas():
        params = schema.parameters
        assert params["type"] == "object"
        assert params["additionalProperties"] is False
        Draft202012Validator.check_schema(params)


def test_no_forbidden_verbs_in_tool_names(sandbox: Sandbox) -> None:
    registry = build_default_registry(_make_settings(sandbox))
    for name in registry.names():
        lowered = name.lower()
        for verb in TOOL_NAME_FORBIDDEN_VERBS:
            assert verb not in lowered, f"Tool name {name!r} contains forbidden verb {verb!r}"


def test_execute_list_files_returns_sandbox_entries(sandbox: Sandbox) -> None:
    registry = build_default_registry(_make_settings(sandbox))
    output = registry.execute("list_files", {})
    assert "notes.txt" in output


def test_build_default_registry_returns_distinct_instances(sandbox: Sandbox) -> None:
    settings = _make_settings(sandbox)
    first = build_default_registry(settings)
    second = build_default_registry(settings)
    assert first is not second


def test_caps_from_settings_reach_the_right_tools(sandbox: Sandbox) -> None:
    """Small distinct caps prove each setting goes to the right tool (no swapped arguments)."""
    (sandbox.root / "long.txt").write_text("x" * 100, encoding="utf-8")
    settings = _make_settings(
        sandbox, MAX_LIST_ENTRIES="1", MAX_READ_BYTES="50", MAX_FILE_CHARS="10"
    )
    registry = build_default_registry(settings)

    listing = registry.execute("list_files", {})
    assert "more entries not shown" in listing

    content = registry.execute("read_file", {"path": "long.txt"})
    assert "first 50 of 100 bytes" in content  # max_read_bytes
    assert "truncated, 40 more characters" in content  # max_file_chars


def test_confirm_rename_declined_changes_nothing(sandbox: Sandbox) -> None:
    snapshot = sandbox.snapshot()
    calls: list[tuple[str, str]] = []

    def decline(old: str, new: str) -> bool:
        calls.append((old, new))
        return False

    confirm: ConfirmRename = decline
    registry = build_default_registry(_make_settings(sandbox), confirm_rename=confirm)
    result = registry.execute("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"})

    assert calls == [("notes.txt", "renamed.txt")]
    assert "declined" in result.lower()
    sandbox.assert_unchanged(snapshot)


def test_confirm_rename_accepted_renames_the_file(sandbox: Sandbox) -> None:
    calls: list[tuple[str, str]] = []

    def accept(old: str, new: str) -> bool:
        calls.append((old, new))
        return True

    registry = build_default_registry(_make_settings(sandbox), confirm_rename=accept)
    result = registry.execute("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"})

    assert calls == [("notes.txt", "renamed.txt")]
    assert result == "Renamed 'notes.txt' to 'renamed.txt'."
    assert (sandbox.root / "renamed.txt").exists()
    assert not (sandbox.root / "notes.txt").exists()


def test_rename_without_a_confirm_callback_proceeds(sandbox: Sandbox) -> None:
    registry = build_default_registry(_make_settings(sandbox))
    registry.execute("rename_file", {"path": "notes.txt", "new_name": "renamed.txt"})
    assert (sandbox.root / "renamed.txt").exists()


def test_build_default_registry_is_fast(sandbox: Sandbox) -> None:
    settings = _make_settings(sandbox)
    build_default_registry(settings)  # warm-up: first call pays one-time costs
    timings = []
    for _ in range(5):
        start = time.perf_counter()
        build_default_registry(settings)
        timings.append((time.perf_counter() - start) * 1000.0)
    assert min(timings) < 20.0, f"build_default_registry best of 5: {min(timings):.2f} ms"


# --- import rule (spec requirement 5) -------------------------------------------------------


def _imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module)
    return modules


def test_tools_init_imports_only_allowed_modules() -> None:
    stdlib = set(sys.stdlib_module_names)
    for module in _imported_modules(TOOLS_INIT):
        allowed = module in ALLOWED_TOOLS_INIT_IMPORTS or module.split(".")[0] in stdlib
        assert allowed, f"tools/__init__.py imports {module!r}, which spec 12 does not allow"
        assert not module.startswith(("assistant.agent", "assistant.llm"))


# --- static least-privilege scan ------------------------------------------------------------


def test_static_scan_src_assistant_has_no_forbidden_calls() -> None:
    py_files = sorted(SRC_ASSISTANT_DIR.rglob("*.py"))
    assert py_files, "Expected Python files under src/assistant/"
    for path in py_files:
        hits = _scan_source(path.read_text(encoding="utf-8"))
        assert not hits, f"{path} contains forbidden patterns: {hits}"


# One snippet per FORBIDDEN token. The coverage test below fails if a token is added, renamed
# or mistyped without a snippet that the scanner really catches.
SNIPPET_PER_TOKEN: dict[str, str] = {
    "os.remove": "os.remove(p)",
    "os.unlink": "os.unlink(p)",
    ".unlink(": "p.unlink()",
    "os.rmdir": "os.rmdir(p)",
    ".rmdir(": "p.rmdir()",
    "shutil.rmtree": "shutil.rmtree(p)",
    "shutil.move": "shutil.move(a, b)",
    "Path.replace": "Path.replace(a, b)",
    ".write_text(": "p.write_text('x')",
    ".write_bytes(": "p.write_bytes(b'x')",
    "os.system": "os.system('x')",
    "subprocess": "subprocess.run(x)",
    "eval(": "eval(x)",
    "exec(": "exec(x)",
}


def test_every_forbidden_token_has_a_snippet() -> None:
    assert set(SNIPPET_PER_TOKEN) == set(FORBIDDEN)


@pytest.mark.parametrize("token", FORBIDDEN)
def test_scanner_flags_each_forbidden_token(token: str) -> None:
    assert token in _scan_source(SNIPPET_PER_TOKEN[token] + "\n")


@pytest.mark.parametrize("mode", ["w", "a", "x", "r+", "wb", "ab", "w+", "a+", "x+", "rb+", "r+b"])
def test_scanner_flags_write_modes(mode: str) -> None:
    for snippet in (
        f'open(p, "{mode}")',
        f'open(p, mode="{mode}")',
        f'open(p, encoding="utf-8", mode="{mode}")',
        f'p.open("{mode}")',
        f'p.open(mode="{mode}")',
        f'open(Path("a"), "{mode}")',
        f'open(os.path.join(a, b), "{mode}")',
        f'open(\n    p,\n    "{mode}",\n)',
    ):
        assert _scan_source(snippet + "\n") == ["open(<write-mode>)"], snippet


def test_scanner_flags_a_mode_it_cannot_read() -> None:
    assert _scan_source("open(p, mode)\n") == ["open(<write-mode>)"]


@pytest.mark.parametrize(
    "snippet",
    [
        'open(p, "r")',
        'open(p, "rb")',
        'p.open("rb")',
        "p.read_text()",
        'text.replace("a", "b")',  # str.replace is legitimate (spec requirement 7)
        "os.chmod(p, mode=0o600)",  # a `mode=` keyword on a call that is not open()
        "retrieval(x)",  # contains "eval(" but is a different name
        "pos.remove(x)",  # contains "os.remove" but is a different name
        "# os.remove(x)",
        "x = 1  # shutil.rmtree(p)",
    ],
)
def test_scanner_accepts_safe_code(snippet: str) -> None:
    assert _scan_source(snippet + "\n") == []


@pytest.mark.parametrize(
    ("snippet", "expected"),
    [
        ('x = "#"; os.remove(p)', ["os.remove"]),  # '#' inside a string hides nothing
        ("from os import remove", ["from os import remove"]),
        ("from shutil import rmtree", ["from shutil import rmtree"]),
        ("import os as o\no.remove(p)", ["os.remove"]),  # alias resolved to its module
        ('import os\ngetattr(os, "remove")', ["getattr(os, 'remove')"]),
    ],
)
def test_scanner_catches_evasions(snippet: str, expected: list[str]) -> None:
    hits = _scan_source(snippet + "\n")
    assert hits, snippet
    for hit in expected:
        assert hit in hits, (snippet, hits)


def test_scanner_reports_unparseable_source() -> None:
    assert _scan_source("def (:\n") == ["unparseable-source"]
