"""Tests for src/assistant/logtext.py."""

import unicodedata
from pathlib import Path

import pytest

from assistant.logtext import DEFAULT_LOG_CHARS, safe_log_text


class _BrokenStr:
    def __str__(self) -> str:
        raise RuntimeError("boom")


def test_newline_forged_log_becomes_single_line() -> None:
    result = safe_log_text("a.txt\nERROR forged")
    assert "\n" not in result
    assert result == "a.txt ERROR forged"
    assert all(unicodedata.category(ch) != "Cc" for ch in result)


@pytest.mark.parametrize(
    "sep",
    ["\n", "\r", "\r\n", "\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"],
)
def test_every_line_separator_keeps_one_line(sep: str) -> None:
    result = safe_log_text(f"a{sep}b ERROR forged")
    assert len(result.splitlines()) == 1
    assert all(unicodedata.category(ch) not in ("Cc", "Cf", "Cs") for ch in result)


def test_separator_replacement_rules_are_pinned() -> None:
    assert safe_log_text("a\x85b") == "a b"  # \x85 becomes a space
    assert safe_log_text("a\u2028b") == "a b"
    assert safe_log_text("a\x1bb") == "ab"  # other Cc characters are removed, not spaced


def test_lone_surrogate_removed() -> None:
    assert safe_log_text("a\ud800b") == "ab"


def test_spaces_collapse_after_format_chars_removed() -> None:
    assert safe_log_text("a \u200b b") == "a b"


def test_control_and_format_chars_removed_and_spaces_collapsed() -> None:
    text = "  a\r\tb\x1bc\u200bd\u202ee\u2028f\u2029g   h  "
    assert safe_log_text(text) == "a bcde f g h"


def test_long_text_cut_with_ellipsis() -> None:
    result = safe_log_text("a" * 30, max_chars=10)
    assert len(result) == 10
    assert result == "aaaaaaa..."


def test_exact_max_chars_not_cut() -> None:
    assert safe_log_text("a" * 10, max_chars=10) == "a" * 10


def test_small_max_chars_handled_safely() -> None:
    assert safe_log_text("abcdef", max_chars=3) == "abc"
    assert safe_log_text("abcdef", max_chars=1) == "a"
    assert safe_log_text("abcdef", max_chars=0) == ""


def test_non_string_values_converted() -> None:
    assert safe_log_text(None) == "None"
    assert safe_log_text(42) == "42"
    assert safe_log_text(Path("dir/file.txt")) == str(Path("dir/file.txt"))
    assert safe_log_text([1, 2]) == "[1, 2]"


def test_unprintable_object_returns_fallback() -> None:
    assert safe_log_text(_BrokenStr()) == "<unprintable>"


def test_unprintable_fallback_respects_max_chars() -> None:
    result = safe_log_text(_BrokenStr(), max_chars=5)
    assert len(result) <= 5
    assert result == "<u..."


def test_empty_string_returns_empty() -> None:
    assert safe_log_text("") == ""


def test_default_limit_is_default_log_chars() -> None:
    assert DEFAULT_LOG_CHARS == 80
    result = safe_log_text("x" * 100)
    assert len(result) == 80
    assert result.endswith("...")
