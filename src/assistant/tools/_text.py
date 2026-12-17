"""Untrusted text cleaning and truncation helpers."""

import re
import unicodedata

TRUNCATION_MARKER_TEMPLATE = "\n... [truncated, {n} more characters]"

_HSPACE_RE = re.compile(r"[ \t]+")
_TRAILING_SPACE_RE = re.compile(r" +\n")
_EXCESS_NEWLINES_RE = re.compile(r"\n{3,}")
_REMOVABLE_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})


def clean_text(text: str, max_chars: int) -> str:
    """Normalise, strip unsafe control/format chars, collapse whitespace, and cap length."""
    if max_chars < 1:
        raise ValueError(f"max_chars must be at least 1, got {max_chars}")

    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Classify only unique characters so 1 MB inputs stay fast via C-level str.translate.
    drop_table = {
        ord(ch): None
        for ch in set(text)
        if ch not in ("\n", "\t") and unicodedata.category(ch) in _REMOVABLE_CATEGORIES
    }
    if drop_table:
        text = text.translate(drop_table)

    text = _HSPACE_RE.sub(" ", text)
    text = _TRAILING_SPACE_RE.sub("\n", text)
    text = _EXCESS_NEWLINES_RE.sub("\n\n", text)
    cleaned = text.strip()

    if len(cleaned) > max_chars:
        excess = len(cleaned) - max_chars
        return f"{cleaned[:max_chars]}{TRUNCATION_MARKER_TEMPLATE.format(n=excess)}"
    return cleaned
