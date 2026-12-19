"""Sandbox path validation and containment helpers."""

from __future__ import annotations

import os
import re
import stat
import unicodedata
from pathlib import Path, PureWindowsPath

from assistant.errors import SandboxError

# Windows reparse tags for a directory symlink and a junction (mount point). Matching the tag,
# not the generic reparse-point attribute, avoids flagging OneDrive placeholder folders.
LINK_REPARSE_TAGS: frozenset[int] = frozenset({0xA000000C, 0xA0000003})

RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

MAX_NAME_LENGTH: int = 255

_FORBIDDEN_NAME_CHARS: frozenset[str] = frozenset('/\\\x00:<>"|?*')


def _is_reserved_device_name(component: str) -> bool:
    """Return True if component (ignoring any extension) is a Windows device name.

    Windows also strips spaces before the extension, so ``"NUL .txt"`` is the NUL device.
    """
    stem = component.split(".", 1)[0].rstrip(" ").upper()
    return stem in RESERVED_NAMES


def is_link_stat(st: os.stat_result) -> bool:
    """Return True if ``st`` (from ``lstat``) describes a symlink or a Windows junction."""
    tag = getattr(st, "st_reparse_tag", 0)
    return stat.S_ISLNK(st.st_mode) or tag in LINK_REPARSE_TAGS


def paths_equal(a: Path, b: Path) -> bool:
    """Compare two paths the way the OS does: ignoring case on Windows, exactly elsewhere."""
    return os.path.normcase(str(a)) == os.path.normcase(str(b))


# The only format (Cf) characters a name may contain: the zero-width non-joiner and joiner
# (Persian, Urdu, Indic scripts and emoji sequences need them) and the left/right marks.
_ALLOWED_FORMAT_CHARS: frozenset[str] = frozenset({"\u200c", "\u200d", "\u200e", "\u200f"})

# Characters that are not Cf but still render as nothing or as a blank: an unassigned
# default-ignorable code point, the specials block, the Hangul fillers and the blank Braille cell.
_BLANK_LOOKALIKES: frozenset[str] = frozenset(
    {"\u2065", "\u3164", "\u115f", "\u1160", "\uffa0", "\u2800"}
    | {chr(c) for c in range(0xFFF0, 0xFFF9)}
)


def _is_unprintable(ch: str) -> bool:
    """Return True for characters that can hide or reorder text shown to the user.

    That is control characters (C0, DEL, C1), lone surrogates, line and paragraph separators,
    every format character except the few above (soft hyphen, word joiner, bidi overrides and
    isolates, tag characters, byte order mark and so on) and the blank lookalikes. A name
    containing one could be shown in a confirmation prompt as something other than what it is.
    Variation selectors are allowed: emoji need them.
    """
    category = unicodedata.category(ch)
    if category == "Cf":
        return ch not in _ALLOWED_FORMAT_CHARS
    return category in ("Cc", "Cs", "Zl", "Zp") or ch in _BLANK_LOOKALIKES


def _safe_resolve(path: Path) -> Path:
    """Run ``Path.resolve()`` and turn any failure into a path-free ``SandboxError``.

    ``resolve()`` raises ``OSError`` (too long, access denied), ``RuntimeError`` (symlink or
    junction loop) and, on some platforms, ``ValueError`` (unencodable characters). The messages
    of all three can contain the absolute host path, so none may escape or be chained. The
    ``SandboxError`` is raised outside the ``except`` block so that neither ``__cause__`` nor
    ``__context__`` keeps the original exception.
    """
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        pass
    raise SandboxError("invalid path")


def resolve_in_sandbox(root: Path, user_path: str) -> Path:
    """Resolve a model-supplied relative path inside ``root`` or raise ``SandboxError``."""
    if not user_path or not user_path.strip() or "\x00" in user_path:
        raise SandboxError("invalid path")

    if (
        user_path.startswith(("/", "\\"))
        or Path(user_path).is_absolute()
        or bool(PureWindowsPath(user_path).drive)
    ):
        raise SandboxError("absolute paths are not allowed")

    for component in re.split(r"[/\\]", user_path):
        if not component:
            continue
        if ":" in component or _is_reserved_device_name(component):
            raise SandboxError("invalid path")
        if component not in (".", "..") and component.endswith((".", " ")):
            raise SandboxError("invalid path")

    resolved_root = _safe_resolve(root)
    resolved = _safe_resolve(resolved_root / user_path)

    if resolved != resolved_root and not resolved.is_relative_to(resolved_root):
        raise SandboxError("path is outside the sandbox")

    return resolved


def validate_new_name(name: str) -> str:
    """Validate a single filename (no directory separators) for rename."""
    if (
        not name
        or name in (".", "..")
        or len(name) > MAX_NAME_LENGTH
        or any(ch in _FORBIDDEN_NAME_CHARS or _is_unprintable(ch) for ch in name)
        or name.endswith((".", " "))
        or _is_reserved_device_name(name)
    ):
        raise SandboxError("invalid file name")

    return name


def display_path(root: Path, path: Path) -> str:
    """Return a sandbox-relative POSIX path for ``path``, or ``"."`` for ``root``.

    ``path`` should be an absolute path (for example from ``resolve_in_sandbox`` or
    ``iterdir()``); a relative one is taken relative to ``root``, never the working directory.
    Symlinks are followed, so an in-sandbox link is shown under its target's name and a link to
    an outside target raises ``SandboxError``: callers listing a folder catch it per entry.
    """
    resolved_root = _safe_resolve(root)
    resolved = _safe_resolve(path if path.is_absolute() else resolved_root / path)

    if resolved == resolved_root:
        return "."
    if resolved.is_relative_to(resolved_root):
        return resolved.relative_to(resolved_root).as_posix()

    raise SandboxError("path is outside the sandbox")
