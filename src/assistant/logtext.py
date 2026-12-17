"""Single-line log sanitization helper for untrusted values."""

import re
import unicodedata

DEFAULT_LOG_CHARS = 80

_LINE_AND_TAB_RE = re.compile(r"[\n\r\t\x85\u2028\u2029]")
_SPACES_RE = re.compile(r" +")
# Cs is removed too (spec section 4 forbids Cc/Cf/Cs in the output): a lone surrogate, e.g. from a
# surrogateescape'd file name, would make a UTF-8 log handler raise and lose the record.
_REMOVABLE_CATEGORIES = frozenset({"Cc", "Cf", "Cs"})
_UNPRINTABLE = "<unprintable>"


def safe_log_text(value: object, max_chars: int = DEFAULT_LOG_CHARS) -> str:
    """Convert any value to a single-line, control-char-free, length-capped log string."""
    if max_chars < 1:
        return ""

    try:
        text = str(value)
    except Exception:
        # Fall through so the fallback text obeys max_chars like any other value.
        text = _UNPRINTABLE

    text = _LINE_AND_TAB_RE.sub(" ", text)

    drop_table = {
        ord(ch): None for ch in set(text) if unicodedata.category(ch) in _REMOVABLE_CATEGORIES
    }
    if drop_table:
        text = text.translate(drop_table)

    cleaned = _SPACES_RE.sub(" ", text).strip()

    if len(cleaned) <= max_chars:
        return cleaned
    if max_chars <= 3:
        return cleaned[:max_chars]
    return f"{cleaned[: max_chars - 3]}..."
