# 08. Text Cleaning and Log Sanitization

- **Roadmap source**: `spec-roadmap.md`, Sprint 3 > Task 3.2 (subtasks 3.2.1 to 3.2.3)
- **Branch**: `feature/text-cleaning`
- **Estimate**: 4 h
- **Status**: Not started

## 1. Overview

Two small helpers that treat outside text as untrusted. `tools/_text.py` cleans file text before it reaches the model. `logtext.py` makes strings (file names, paths, file text) safe for a single-line log message.

Business value: invisible or control characters can hide instructions or forge log lines. Cleaning them at one place removes a whole class of surprises.

Relation to the roadmap: second task of Sprint 3. Used by specs 09 and 10 (cleaning) and 17 (logging).

## 2. Goals and Non-Goals

**Goals**
- Remove control and invisible characters, normalise whitespace, cap length with a visible marker.
- A log-safe formatter: one line, bounded, no control characters.

**Non-goals**
- Detecting or blocking prompt-injection text (it stays as data; specs 14 and 20 prove it changes nothing).
- Encoding detection (spec 10).

## 3. Functional Requirements

**`tools/_text.py`** (imports only the standard library)
1. `clean_text(text: str, max_chars: int) -> str`; `max_chars` must be at least 1, otherwise `ValueError`.
2. Normalise `\r\n` and `\r` to `\n`.
3. Remove every character whose Unicode category is `Cc` (control) except `\n` and `\t`, every `Cf` (format: zero-width space, zero-width joiner, bidirectional overrides, byte order mark), and every `Cs` (surrogate).
4. Replace each run of spaces and tabs with one space; remove spaces at the end of each line; replace three or more consecutive newlines with two; strip leading and trailing whitespace of the whole text. Line breaks are kept because they carry the structure of a file (this differs from "collapse all whitespace" in the roadmap; see section 10).
5. If the cleaned text is longer than `max_chars`, cut it to `max_chars` characters and append the marker `\n... [truncated, N more characters]`, where `N` is the number of characters removed. The marker is not counted in `max_chars`, so the result may be longer than `max_chars` by the marker length.
6. `TRUNCATION_MARKER_TEMPLATE` is a module constant so the same wording is used everywhere.
7. Cleaning is idempotent: `clean_text(clean_text(x, n), n)` equals `clean_text(x, n)` when no truncation happened.

**`logtext.py`** (imports only the standard library)
8. `safe_log_text(value: object, max_chars: int = 80) -> str` converts the value with `str()`, removes `Cc` and `Cf` characters (including newlines and tabs, replaced by a single space), collapses runs of spaces, and cuts to `max_chars` characters, ending with `...` when cut.
9. It never raises for any input: an object whose `__str__` raises returns the string `<unprintable>`.

**Tests**
10. `tests/test_text.py` covers: normal text unchanged; control characters removed; zero-width and bidi characters removed; CRLF normalised; whitespace runs; empty input returns `""`; text exactly `max_chars` long gets no marker; one character over gets the marker with `N = 1`; idempotence; `max_chars=0` raises.
11. `tests/test_logtext.py` covers: a name containing `\n` and a fake log line logs as a single line; long text is cut; a non-string value; an object whose `__str__` raises.

## 4. Non-Functional Requirements

- **Security**: after `clean_text` or `safe_log_text`, the output contains no character from categories `Cc` (except `\n` and `\t` for `clean_text`), `Cf` or `Cs`.
- **Performance**: `clean_text` processes 1 MB of text in under 200 ms; it never loads more than the input into memory twice.
- **Dependencies**: standard library only.

## 5. User Stories

**US-1: Hidden characters removed**
- Given file text containing a zero-width space between the letters of a word
- When `clean_text` runs
- Then the output contains the word without the hidden character.

**US-2: Truncation is visible**
- Given 10,000 characters of text and `max_chars=6000`
- When `clean_text` runs
- Then the result is 6,000 characters followed by `... [truncated, 4000 more characters]`.

**US-3: Forged log lines blocked**
- Given a file named `a.txt\nERROR forged`
- When the name goes through `safe_log_text`
- Then the log message stays on a single line.

## 6. Dependencies

- Spec 01 only (no package imports).
- Libraries: standard library (`unicodedata`, `re`).

## 7. Data Model and Key Entities

No entities. Constants: `TRUNCATION_MARKER_TEMPLATE = "\n... [truncated, {n} more characters]"`, `DEFAULT_LOG_CHARS = 80`.

## 8. Interface Contracts

```python
def clean_text(text: str, max_chars: int) -> str: ...
def safe_log_text(value: object, max_chars: int = 80) -> str: ...
```

## 9. Edge Cases and Error Handling

- Text made only of removable characters becomes `""`.
- A combining character at the cut point may be separated from its base; accepted.
- `N` counts characters after cleaning, not bytes of the original.
- Emoji and other non-ASCII letters are kept (only control, format and surrogate categories are removed).
- Right-to-left text is kept; only the invisible bidi override characters (category `Cf`) are removed.

## 10. Open Questions and Assumptions

- **Contradiction flagged**: the roadmap says "collapse whitespace" (subtask 3.2.1); this spec preserves line breaks so summaries keep a document's structure. Confirm.
- **Open**: the truncation marker wording is also needed in the agent for observation truncation (spec 16). The structure file forbids `agent.py` from importing tool modules, so spec 16 duplicates the wording instead of importing `_text`. A shared location (for example `models.py`) could remove the duplication.

## 11. Milestones

1. **M1** (1.5 h): `_text.py` and its tests.
2. **M2** (1 h): `logtext.py`.
3. **M3** (1.5 h): `tests/test_text.py` and `tests/test_logtext.py` completed.
