"""Rename one existing regular file inside the sandbox."""

from __future__ import annotations

import logging
import re
import stat
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from assistant.errors import SandboxError, ToolExecutionError
from assistant.logtext import safe_log_text
from assistant.models import ToolSchema
from assistant.tools._sandbox import (
    display_path,
    is_link_stat,
    paths_equal,
    resolve_in_sandbox,
    validate_new_name,
)
from assistant.tools.registry import ToolFunction

logger = logging.getLogger(__name__)

ConfirmRename = Callable[[str, str], bool]

_ESCAPED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


def _shown(text: str) -> str:
    """Return ``text`` in a form that is safe to show to a person or the model.

    Control, format, surrogate and line or paragraph separator characters are written as
    ``\\uXXXX`` instead of being removed, so two names that differ only by an invisible
    character still look different, and nothing can hide or reorder the text (for example
    U+202E). A quote is escaped too, so a name cannot break the ``'old' to 'new'`` framing.
    """
    out: list[str] = []
    for ch in text:
        if ch == "'":
            out.append("\\'")
        elif unicodedata.category(ch) in _ESCAPED_CATEGORIES:
            code = ord(ch)
            out.append(f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}")
        else:
            out.append(ch)
    return "".join(out)


def _lexical_source(root: Path, user_path: str) -> tuple[Path, str] | None:
    """Return the source path as the model wrote it (links not followed) and its display form.

    ``resolve_in_sandbox`` follows links, so ``lstat`` on its result describes the link's target
    and a link would pass as a regular file. This rebuilds the path component by component
    instead. Returns ``None`` when there is no leaf name (for example ``"."``). A path that
    starts with ``..`` is refused: it can only stay inside the sandbox by leaving it and coming
    back, and then there is no way to tell which links it went through.
    """
    parts: list[str] = []
    for component in re.split(r"[/\\]", user_path):
        if component in ("", "."):
            continue
        if component == "..":
            if not parts:
                raise SandboxError("path must not start with '..'")
            parts.pop()
            continue
        parts.append(component)
    if not parts:
        return None
    return resolve_in_sandbox(root, ".").joinpath(*parts), "/".join(parts)


def _locate_source(root: Path, user_path: str) -> tuple[Path, str]:
    """Check that ``user_path`` names an existing regular file; return it and its display form.

    This is steps (a) to (c). It runs once before the prompt and once after, because a prompt
    can take long enough for the folder to change. Raises ``SandboxError`` or
    ``ToolExecutionError``; nothing is changed on disk.
    """
    resolved = resolve_in_sandbox(root, user_path)
    old_display = display_path(root, resolved)
    lexical = _lexical_source(root, user_path)
    entry, entry_display = lexical if lexical is not None else (resolved, old_display)
    shown = _shown(entry_display)

    # Inspect the entry itself, not the target of a link. Errors are raised outside the except
    # blocks so an OSError (which may hold a host path) is not attached to what the model sees.
    err_msg: str | None = None
    st: Any = None
    try:
        st = entry.lstat()
    except (FileNotFoundError, NotADirectoryError):
        err_msg = f"file '{shown}' not found"
    except PermissionError:
        err_msg = f"cannot rename '{shown}' (permission denied)"
    except OSError:
        err_msg = f"cannot rename '{shown}'"
    if err_msg is not None:
        raise ToolExecutionError(err_msg)

    if is_link_stat(st) or not stat.S_ISREG(st.st_mode):
        raise ToolExecutionError(f"'{shown}' is not a regular file")
    # A link in a folder of the path, or a name that is not the real one (such as a Windows
    # short name), makes the resolved path differ from the path as written.
    if not paths_equal(entry, resolved):
        raise ToolExecutionError(
            f"'{shown}' is reached through a link, an alias or a short name; "
            "use the real path of the file"
        )
    return resolved, old_display


def _has_clash(parent: Path, source_name: str, new_name: str, old_display: str) -> bool:
    """Return True if another entry in ``parent`` has a name equal to ``new_name`` by casefold."""
    names: list[str] = []
    failed = False
    try:
        names = [entry.name for entry in parent.iterdir()]
    except OSError:
        failed = True
    if failed:
        # Raised outside the except block so the OSError (which may hold a host path) is not
        # attached to the error that reaches the model.
        raise ToolExecutionError(f"could not rename '{_shown(old_display)}'")
    folded = new_name.casefold()
    return any(name != source_name and name.casefold() == folded for name in names)


def build_rename_file_tool(
    root: Path, confirm: ConfirmRename | None = None
) -> tuple[ToolSchema, ToolFunction]:
    """Build the ``rename_file`` tool schema and handler bound to ``root``."""
    schema = ToolSchema(
        name="rename_file",
        description=(
            "Rename one existing file to a new plain name in the same folder. "
            "Never overwrites and never moves a file. The user may be asked to confirm."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "minLength": 1, "maxLength": 260},
                "new_name": {"type": "string", "minLength": 1, "maxLength": 255},
            },
            "required": ["path", "new_name"],
            "additionalProperties": False,
        },
    )

    def handler(args: dict[str, Any]) -> str:
        # (a) to (c): the source exists, is inside the sandbox and is a regular file, not a link.
        resolved, old_display = _locate_source(root, args["path"])

        # (d) Validate new_name as a plain filename.
        new_name = validate_new_name(args["new_name"])

        # (e) Build the target in the same folder and pass it through the guard again.
        # The target keeps the exact case asked for: a resolved path would report the on-disk
        # case, which would turn a case-only rename into a rename to the same name.
        parent_display = display_path(root, resolved.parent)
        new_display = new_name if parent_display == "." else f"{parent_display}/{new_name}"
        resolve_in_sandbox(root, new_display)
        target = resolved.parent / new_name
        shown_old = _shown(old_display)
        shown_new = _shown(new_display)

        # (f) Same-name check, then case-insensitive clash check in the same folder.
        if new_name == resolved.name:
            raise ToolExecutionError("the new name is the same as the current name")
        if _has_clash(resolved.parent, resolved.name, new_name, old_display):
            raise ToolExecutionError(f"'{shown_new}' already exists")

        # (g) Ask the user to confirm if a callback was supplied. The names are untrusted, so
        # the prompt gets the escaped form: what the user approves is what is renamed.
        if confirm is not None:
            if not confirm(shown_old, shown_new):
                return (
                    f"The user declined to rename '{shown_old}' to '{shown_new}'. "
                    "Nothing was changed."
                )
            # The prompt can take a long time. Check again that the source is still the same
            # regular file and that nobody created the target meanwhile (Path.rename overwrites
            # silently on some platforms).
            again, _ = _locate_source(root, args["path"])
            if again != resolved:
                raise ToolExecutionError(f"could not rename '{shown_old}'")
            if _has_clash(resolved.parent, resolved.name, new_name, old_display):
                raise ToolExecutionError(f"'{shown_new}' already exists")

        # (h) Perform the rename.
        try:
            resolved.rename(target)
        except OSError as exc:
            raise ToolExecutionError(f"could not rename '{shown_old}'") from exc

        logger.info(
            "rename old='%s' new='%s'",
            safe_log_text(old_display),
            safe_log_text(new_display),
        )
        return f"Renamed '{shown_old}' to '{_shown(new_name)}'."

    return schema, handler
