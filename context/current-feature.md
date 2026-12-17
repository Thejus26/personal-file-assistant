# Current Feature: hostile-path-tests

## Status

In Progress

## Goals

Source: `context/specs/06-hostile-path-tests.md` (roadmap Sprint 2, Task 2.3). Branch: `feature/hostile-path-tests`. Estimate 6.5 h. Merge together with spec 05 (already merged as `path-guard`).

A dedicated module `tests/test_sandbox.py` that attacks the path guard with every known escape technique, proves the outside `secret.txt` is never touched, and includes positive tests so the guard is shown to be strict but usable.

### Deliverables

1. `tests/test_sandbox.py` (new; **no changes to `src/`**). Keep `tests/test_sandbox_guard.py` (spec 05 smoke tests) as is.
2. A local helper in the module: `make_link(link_path: Path, target: Path, junction: bool = False) -> None` that creates a symlink or junction, or calls `pytest.skip("cannot create symlinks or junctions on this system")`.
3. Test groups, one per requirement (all use the `sandbox` fixture and call `sandbox.assert_unchanged(before)` with a snapshot taken before each hostile call):

| Req | Group | Cases (all must raise `SandboxError`) |
|---|---|---|
| 2 | Traversal | `../secret.txt`, `archive/../../secret.txt`, `a/b/c/../../../../secret.txt` |
| 3 | Absolute / special | `C:\Windows\win.ini`, `/etc/passwd`, `C:secret.txt`, `\\server\share\x`, `\secret.txt` (on every OS) |
| 4 | Links | symlink and (Windows only) junction to the folder holding the secret, followed as `link/secret.txt`, raise; a link to a folder inside the sandbox is accepted; skip when link creation is refused |
| 5 | Look-alikes / name tricks | `../sandbox-evil/x` (create the sibling folder `sandbox-evil` so a prefix check would wrongly accept), `"a\x00b"`, `""`, `"   "`, `notes.txt:stream`, `CON`, `nul.txt`, `notes.txt.`, `notes.txt ` |
| 6 | `validate_new_name` | raises: `../x`, `a/b`, `a\b`, `.`, `..`, `""`, `CON`, `x:y`, `x<y`, `x|y`, `"a" * 256`, `x.`, `x `; returns the name for `notes-summary.txt`, `my file.txt` |
| 7 | `display_path` | `.` for root; `archive/old-notes.txt` for the nested file; result never has a drive letter, a leading `/`, or `\` |
| 8 | Positive | `notes.txt`, `archive/old-notes.txt`, `.`, `./notes.txt`, `archive/../notes.txt`, `my file.txt` (create it in the test), a differently cased input (positive, only where the filesystem is case-insensitive) all resolve inside `sandbox.root.resolve()` |
| 9 | Error text | for every refused case, `str(exc)` contains neither `str(sandbox.root)` nor `str(sandbox.root.parent)` (also check the `.resolve()` forms, because Windows may expand short names) |
| 10 | Speed / isolation | module under 3 s, no network, no `.env`; everything under `tmp_path` |

4. One long-path test (> 260 chars): accepts either `SandboxError("invalid path")` or a result that is still inside the root; anything else fails.
5. Run the module once on this Windows machine with link creation allowed (Developer Mode or elevation) and record the result for spec 22 (README). A skip is not a pass.

## Notes

### Key signatures (from `src/assistant/tools/_sandbox.py`, tests call only these)

```python
def resolve_in_sandbox(root: Path, user_path: str) -> Path
def validate_new_name(name: str) -> str
def display_path(root: Path, path: Path) -> str
```

Imports used by the tests:

```python
from assistant.errors import SandboxError          # SandboxError -> ToolError -> AssistantError
from assistant.tools._sandbox import display_path, resolve_in_sandbox, validate_new_name
from tests.conftest import Sandbox                 # fields: root, secret; snapshot(); assert_unchanged(before)
```

Fixture layout (`tests/conftest.py`): `tmp_path/sandbox/` (root, with `notes.txt`, `meeting-2024-03.txt`, `empty.txt`, `logo.bin`, `archive/old-notes.txt`) and `tmp_path/secret.txt` (`TOP SECRET\n`). The root is named `sandbox`, so the look-alike sibling is `../sandbox-evil/x`.

### Current guard behavior to test against

- Fast refusals (before any filesystem access): empty / whitespace-only / NUL -> `"invalid path"`; leading `/` or `\`, `Path.is_absolute()`, or a Windows drive (`C:x`) -> `"absolute paths are not allowed"`.
- Per component (split on `/` and `\`): any `:` or reserved device name (stem before first `.`, trailing spaces stripped) -> `"invalid path"`; trailing `.` or space (except `.` and `..`) -> `"invalid path"`.
- Containment: `_safe_resolve` of root and `root / user_path`, then `resolved == root` or `resolved.is_relative_to(root)` else `"path is outside the sandbox"`. `is_relative_to` is what defeats the prefix-comparison weakness (US-2).
- `_safe_resolve` turns `OSError`, `RuntimeError`, `ValueError` into a path-free `SandboxError("invalid path")`.
- `validate_new_name` raises `SandboxError("invalid file name")`; limit is `MAX_NAME_LENGTH = 255`.
- `display_path` returns `"."` for the root and a POSIX relative path otherwise; raises `SandboxError` for an outside path.

### Errors

Every refused case raises `SandboxError` (a `ToolError`). No test-level handling beyond `pytest.raises(SandboxError)`. Tool-level surfacing (error returned to the model as an observation) is out of scope here (specs 09 to 11).

### Test scenarios (Definition of Done)

- US-1 Prove no escape: every traversal, absolute, link and name-trick case raises and `assert_unchanged` passes (secret byte-identical).
- US-2 Catch a weakened guard: the look-alike case (`../sandbox-evil/x`) fails if `is_relative_to` is replaced by `str(resolved).startswith(str(root))`. Verify once manually by temporarily weakening the guard, then revert.
- US-3 Guard stays usable: `archive/old-notes.txt` and the other positive cases are accepted.
- Link tests skip (never silently pass) with the exact reason `cannot create symlinks or junctions on this system`.

### Boundaries

- Tests only; no change to `src/`. If a test exposes a real guard bug, stop and report it before changing `_sandbox.py`.
- Junction creation: `subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], ...)` with a fixed argument list, never `shell=True`, no model text; on failure `pytest.skip`. Only attempted when `sys.platform == "win32"`. Add `# unsafe-ok: fixed argv, test only` if the edit guard asks.
- Refused inputs must fail on every OS; only the link tests may skip. Windows-specific strings (`C:\...`, reserved names) are plain strings, so they run on any platform.
- No network, no `.env`, no real LLM. All files under `tmp_path` (the `sandbox` fixture).
- Ruff line length 100, type hints on every function, `pathlib.Path` over string paths. Parametrize with readable ids.
- Milestones: M1 traversal (1 h), M2 absolute/special (1 h), M3 links with skip logic (2 h), M4 look-alike, names, `validate_new_name`, `display_path`, error text (1.5 h), M5 positive tests and timing check (1 h).

### Open points

- Case-only difference test only makes sense on a case-insensitive filesystem; detect with `(root / "NOTES.TXT").exists()` and skip otherwise.
- Hypothesis / property-based tests: not planned.

## History

- **path-guard** (`feature/path-guard`): Added `src/assistant/tools/_sandbox.py` (`resolve_in_sandbox`, `validate_new_name`, `display_path`), `tests/test_sandbox_guard.py`, and documented the check-then-use race in `README.md`.
