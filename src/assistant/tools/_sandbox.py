"""Sandbox path validation and containment helpers."""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

from assistant.errors import SandboxError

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
        or any(ch in _FORBIDDEN_NAME_CHARS or ord(ch) < 32 for ch in name)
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
