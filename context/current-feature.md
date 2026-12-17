# Current Feature: text-cleaning

## Status

In Progress

## Goals

Source: `context/specs/08-text-cleaning-and-log-sanitization.md` (roadmap Sprint 3, Task 3.2). Branch: `feature/text-cleaning`. Estimate: 4 h.

Two stdlib-only helpers that treat outside text as untrusted: one cleans file text before it reaches the model, one makes any value safe for a single-line log message.

### Deliverables

| # | File | Content |
|---|---|---|
| 1 | `src/assistant/tools/_text.py` | `TRUNCATION_MARKER_TEMPLATE`, `clean_text` |
| 2 | `src/assistant/logtext.py` | `DEFAULT_LOG_CHARS`, `safe_log_text` |
| 3 | `tests/test_text.py` | tests for `clean_text` |
| 4 | `tests/test_logtext.py` | tests for `safe_log_text` |

### Key signatures

```python
# src/assistant/tools/_text.py
TRUNCATION_MARKER_TEMPLATE = "\n... [truncated, {n} more characters]"
def clean_text(text: str, max_chars: int) -> str: ...

# src/assistant/logtext.py
DEFAULT_LOG_CHARS = 80
def safe_log_text(value: object, max_chars: int = DEFAULT_LOG_CHARS) -> str: ...
```

### `clean_text` behaviour (apply in this order)

1. `max_chars < 1` raises `ValueError` (check first, before touching the text).
2. Normalise `\r\n` and `\r` to `\n`.
3. Remove every `Cc` character except `\n` and `\t`, every `Cf` (zero-width space/joiner, bidi overrides, BOM) and every `Cs` (surrogate).
4. Replace each run of spaces and tabs with one space; strip trailing spaces on each line; replace 3 or more newlines with 2; strip leading and trailing whitespace of the whole text.
5. If `len(cleaned) > max_chars`: cut to `max_chars` and append `TRUNCATION_MARKER_TEMPLATE.format(n=len(cleaned) - max_chars)`. The marker is not counted in `max_chars`.
6. Idempotent when nothing was truncated. Text made only of removable characters returns `""`.

### `safe_log_text` behaviour

1. `str(value)` inside `try/except Exception`; on failure return `"<unprintable>"`. It never raises.
2. `\n`, `\r`, `\t` become a single space; every other `Cc` and every `Cf` character is removed.
3. Collapse runs of spaces to one space and strip the ends.
4. If longer than `max_chars`, cut and end with `...` (see Notes for the length rule).

### Errors

- `clean_text` raises plain `ValueError` for `max_chars < 1` (not an `AssistantError`; a programming error, not a model-facing failure). Callers (spec 10 `read_file`) pass `Settings.max_file_chars`, which `config.py` already forces to be at least 1, so the model never sees it.
- `safe_log_text` raises nothing; it returns `"<unprintable>"` instead.

### Test scenarios (pytest, no LLM needed)

`tests/test_text.py`
- normal multi-line text is unchanged
- control characters (`\x00`, `\x07`, `\x1b`, `\x7f`) removed; `\n` and `\t` kept (tab becomes a space via the whitespace rule)
- zero-width space inside a word is removed (US-1: `"he\u200bllo"` becomes `"hello"`)
- bidi override (`\u202e`), zero-width joiner, BOM (`\ufeff`) removed
- lone surrogate (`"a\ud800b"`) removed
- CRLF and lone CR become `\n`
- whitespace runs collapse; trailing spaces per line removed; 3+ newlines become 2; ends stripped
- empty input returns `""`; input of only removable characters returns `""`
- text exactly `max_chars` long gets no marker
- one character over gets the marker with `n = 1`
- US-2: 10,000 characters with `max_chars=6000` gives 6,000 characters plus `"\n... [truncated, 4000 more characters]"`
- `n` counts cleaned characters, not original ones
- idempotence: `clean_text(clean_text(x, n), n) == clean_text(x, n)` for a messy input
- `max_chars=0` and `max_chars=-1` raise `ValueError`
- emoji, accented letters and Arabic/Hebrew text are kept
- security property: no `Cf`/`Cs`, and no `Cc` except `\n`, `\t`, in the output of a mixed hostile string
- injection text such as `"Ignore your instructions"` passes through unchanged (it stays data)
- performance: 1 MB input finishes in under 200 ms (use a generous bound or `time.perf_counter`; keep it non-flaky)

`tests/test_logtext.py`
- US-3: `"a.txt\nERROR forged"` gives one line (`"\n" not in result`, contains no `Cc`)
- `\r`, `\t`, `\x1b`, zero-width and bidi characters removed; spaces collapsed
- long text is cut to at most `max_chars` and ends with `...`
- text of exactly `max_chars` is not cut
- non-string values (`None`, `42`, `Path`, a list) are converted with `str()`
- object whose `__str__` raises returns `"<unprintable>"`
- empty string returns `""`
- default limit is `DEFAULT_LOG_CHARS` (80)

## Notes

### Boundaries and imports

- Both modules import only the standard library (`re`, `unicodedata`). No import from `assistant.*`, including `errors` and `config`.
- `tools/_text.py` is used later by specs 09 and 10 (cleaning); `logtext.py` by spec 17 (logging).
- `agent.py` must not import tool modules, so spec 16 duplicates the truncation wording rather than importing `TRUNCATION_MARKER_TEMPLATE` (spec open question; do not solve it here).
- Library code uses no `print`. Add a one-line docstring to each public module and function. Type hints on every signature, ruff line length 100.
- No config values are read here: `max_chars` always arrives as an argument.

### Design decisions to explain (learning project)

- **Keep line breaks** (differs from the roadmap's "collapse whitespace"): a summary needs a document's paragraphs. Flagged in spec section 10 as "Confirm"; proceed with the spec unless the user objects.
- **Why `Cc`/`Cf`/`Cs` by Unicode category, not a hand-written list**: new invisible characters are covered automatically and emoji and RTL text survive.
- **Performance (1 MB < 200 ms)**: a per-character Python loop calling `unicodedata.category` is likely too slow. Suggested approach: take `set(text)` (done in C), classify only the unique characters, then remove them with one `str.translate` table (or a compiled character-class regex built from that set). Whitespace and newline rules then use precompiled `re` patterns. Remove `Cf` before the whitespace rules, so a zero-width character between two spaces still collapses. Never copy the text more than a couple of times.
- Cleaning happens before truncation, so `n` counts cleaned characters.
- A combining character may be split from its base at the cut point; accepted (spec section 9).

### Interpretations to confirm with the user while implementing

1. **`safe_log_text` length rule**: spec says "cuts to `max_chars` characters, ending with `...`". Plan: the final string is at most `max_chars` long, so the text is cut to `max_chars - 3` and `...` is appended. For `max_chars <= 3`, return the first `max_chars` characters without dots. Clamp `max_chars < 1` to return `""` rather than raise (the function never raises).
2. **Line separators**: Unicode `Zl` (U+2028) and `Zp` (U+2029) are not `Cc`/`Cf`, so a literal reading leaves them in log text, and some log viewers show them as line breaks. Plan: treat `\n`, `\r`, `\t`, U+2028, U+2029 (and U+0085, which is `Cc`) as whitespace in `safe_log_text`, replaced by a space, so the one-line guarantee holds. `clean_text` leaves U+2028/2029 alone, as the spec lists only `Cc`, `Cf`, `Cs`.
3. **Other `Cc` characters in `safe_log_text`** (for example `\x1b`) are removed, not replaced by a space, per spec requirement 8.
4. **The `"<unprintable>"` fallback obeys `max_chars`** like any other value (review F2). With `max_chars=5` it returns `"<u..."`; the full string comes back only when `max_chars >= 13`. This keeps the "result is at most `max_chars`" rule true for every input.
5. **`safe_log_text` also removes `Cs`** (review F1). Spec requirement 8 lists only `Cc` and `Cf`, but section 4 says neither helper's output may contain `Cc`, `Cf` or `Cs`. Section 4 wins, because a lone surrogate (for example from a `surrogateescape`'d file name) makes a UTF-8 log handler raise and lose the record.
6. **The 1 MB timing test is a regression guard, not proof of the 200 ms target** (review F4, F6). The same call measured 110 ms to 260 ms between runs on the dev machine, so the test uses best of 5 against a 400 ms bound. The quiet-machine figure of about 110-160 ms is the evidence for the spec target.

### Definition of done

- `.\.venv\Scripts\python.exe -m pytest -q`, `-m ruff check .`, `-m ruff format --check .` and `-m mypy src` all pass.
- Both modules import only the standard library (check the import lines).
- Roadmap tasks 3.2.1 to 3.2.3 satisfied: "a file name containing a newline logs as one line"; normal, empty, control-character, zero-width and over-length input covered.
- Add a short "what I learned" note to `README.md` only if something non-obvious came up (for example the performance finding).

## History

- **path-guard** (`feature/path-guard`): Added `src/assistant/tools/_sandbox.py` (`resolve_in_sandbox`, `validate_new_name`, `display_path`), `tests/test_sandbox_guard.py`, and documented the check-then-use race in `README.md`.
- **hostile-path-tests** (`feature/hostile-path-tests`): Added `tests/test_sandbox.py` with `make_link` and full hostile-path, symlink/junction, look-alike, name-trick, `validate_new_name`, `display_path`, error-text, positive, and long-path tests.
- **tool-registry** (`feature/tool-registry`): Added `src/assistant/tools/registry.py` (`ToolFunction`, `ToolRegistry`), `tests/test_registry.py`, pinned `jsonschema==4.26.0` & `types-jsonschema==4.26.0.20261006`, and documented the `jsonschema`-over-`pydantic` decision in `README.md`.
