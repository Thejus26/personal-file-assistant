"""List files and folders inside one sandboxed directory."""

from __future__ import annotations

import heapq
import os
import re
from pathlib import Path
from typing import Any, NamedTuple

from assistant.errors import ToolExecutionError
from assistant.models import ToolSchema
from assistant.tools._sandbox import MAX_NAME_LENGTH, display_path, resolve_in_sandbox
from assistant.tools._text import clean_text
from assistant.tools.registry import ToolFunction

# Windows reparse tags for a directory symlink and a junction (mount point). Matching the tag,
# not the generic reparse-point attribute, avoids flagging OneDrive placeholder folders.
_LINK_REPARSE_TAGS = frozenset({0xA000000C, 0xA0000003})

# Characters that could start a new line in the output (clean_text keeps \n and \t).
_LINE_BREAK_RE = re.compile(r"[\r\n\t\u2028\u2029]")
_UNNAMED = "(unnamed)"


class _Item(NamedTuple):
    """One scanned entry, with the fields the sort key needs."""

    group: int  # 0 = folder, 1 = file or link
    folded: str  # case-folded name
    position: int  # on-disk order, so ties keep it
    entry: os.DirEntry[str]
    is_link: bool

    @property
    def sort_key(self) -> tuple[int, str, int]:
        """Folders first, then case-folded name, then on-disk order."""
        return (self.group, self.folded, self.position)


def _display_name(raw: str) -> str:
    """Return a one-line, printable form of a file name (at most 255 characters plus '...')."""
    text = _LINE_BREAK_RE.sub(" ", raw)
    # Cap far above any real name so clean_text never adds its multi-line truncation marker.
    text = clean_text(text, 10**6)
    if not text:
        return _UNNAMED
    if len(text) > MAX_NAME_LENGTH:
        return f"{text[:MAX_NAME_LENGTH]}..."
    return text


def _is_reparse_link(entry: os.DirEntry[str]) -> bool:
    """Return True for a Windows symlink or junction (``is_symlink`` misses junctions on 3.10)."""
    try:
        tag = getattr(entry.stat(follow_symlinks=False), "st_reparse_tag", 0)
    except OSError:
        return False
    return bool(tag in _LINK_REPARSE_TAGS)


def _is_link(entry: os.DirEntry[str], resolved_dir: Path) -> bool:
    """Return True if entry is a symlink or junction, or resolves outside its own folder."""
    if entry.is_symlink() or _is_reparse_link(entry):
        return True
    try:
        is_dir = entry.is_dir(follow_symlinks=False)
    except OSError:
        return True
    if not is_dir:
        return False
    try:
        return Path(entry.path).resolve().parent != resolved_dir
    except (OSError, RuntimeError):
        return True


def _format_entry(entry: os.DirEntry[str], is_link: bool) -> str | None:
    """Format one directory entry line, or return None if it vanished."""
    name = _display_name(entry.name)
    if is_link:
        return f"[link] {name}"
    try:
        if entry.is_dir(follow_symlinks=False):
            return f"[dir] {name}"
        size = entry.stat(follow_symlinks=False).st_size
        return f"[file] {name} ({size} bytes)"
    except FileNotFoundError:
        return None
    except OSError:
        return f"[file] {name} (size unknown)"


def build_list_files_tool(root: Path, max_entries: int) -> tuple[ToolSchema, ToolFunction]:
    """Build the list_files tool schema and handler bound to root."""
    schema = ToolSchema(
        name="list_files",
        description=(
            "List the files and folders directly inside one folder of the sandbox "
            "(the sandbox root by default). Shows names, kinds and file sizes. "
            "Not recursive."
        ),
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "maxLength": 260, "default": "."},
            },
            "additionalProperties": False,
        },
    )

    def list_files(args: dict[str, Any]) -> str:
        raw_path = args.get("path", ".")
        resolved = resolve_in_sandbox(root, raw_path)
        display = display_path(root, resolved)

        if not resolved.exists():
            raise ToolExecutionError(f"folder '{display}' not found")
        if not resolved.is_dir():
            raise ToolExecutionError(f"'{display}' is a file, not a folder")

        items: list[_Item] = []
        failure: str | None = None
        try:
            with os.scandir(resolved) as it:
                for index, entry in enumerate(it):
                    is_link = _is_link(entry, resolved)
                    try:
                        is_dir = not is_link and entry.is_dir(follow_symlinks=False)
                    except OSError:
                        is_dir = False
                    items.append(
                        _Item(0 if is_dir else 1, entry.name.casefold(), index, entry, is_link)
                    )
        except PermissionError:
            failure = f"cannot list '{display}' (permission denied)"
        except OSError:
            # Never include str(OSError): it can carry the absolute host path.
            failure = f"cannot list '{display}'"
        if failure is not None:
            # Raised outside the except blocks so no __cause__/__context__ keeps the OSError.
            raise ToolExecutionError(failure)

        scanned = len(items)
        if scanned == 0:
            return f"The folder '{display}' is empty."

        if max_entries <= 0:
            shown_items: list[_Item] = []
        elif scanned <= max_entries:
            shown_items = sorted(items, key=lambda item: item.sort_key)
        else:
            shown_items = heapq.nsmallest(max_entries, items, key=lambda item: item.sort_key)

        lines: list[str] = []
        for item in shown_items:
            line = _format_entry(item.entry, item.is_link)
            if line is not None:
                lines.append(line)

        # Entries that vanished while formatting are not counted ("the count is what was seen").
        vanished = len(shown_items) - len(lines)
        seen = scanned - vanished
        if seen == 0:
            return f"The folder '{display}' is empty."

        lines.insert(0, f"Contents of '{display}' ({seen} entries):")
        not_shown = scanned - len(shown_items)
        if not_shown > 0:
            lines.append(f"... [{not_shown} more entries not shown]")

        return "\n".join(lines)

    return schema, list_files
