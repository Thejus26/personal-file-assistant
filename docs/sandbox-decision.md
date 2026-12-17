# Sandbox Enforcement Decision

## Context

The personal file assistant (`03-personal-file-assistant`) gives an LLM real permissions to `list`, `read`, `summarize`, and `rename` files inside a single user-configured sandbox folder. It does not delete, write arbitrary content, or execute files. Before implementing the path guard (spec 05), we need to decide whether to enforce the sandbox solely through in-process path validation or to add an OS-level isolation boundary.

## Options

- **Option A — Path checks only:** Every file operation passes through a single in-process guard (`tools/_sandbox.py`) that validates and resolves paths against the sandbox root before any filesystem call.
- **Option B — Path checks plus OS-level restriction:** Keep the in-process path guard and also run the assistant (or its file tools) under an OS-enforced restriction, for example a Windows restricted token (`CreateRestrictedToken`), a Job Object, an AppContainer, or a Linux container or user namespace. What each mechanism can actually confine is not settled by the Microsoft pages checked (see Verification status), so Option B's strength depends on how it is configured.

## Threat comparison

| Threat | Option A (Path checks only) | Option B (Path checks + OS restriction) |
|---|---|---|
| `..` traversal | **Covered:** Reject `..` components and verify the resolved path stays inside the sandbox root. | **Covered:** Same path check. An OS layer could add a second barrier only if the sandbox folder's ACLs are set up for it (inference, unverified). |
| absolute paths | **Covered:** Reject absolute paths before resolution, including drive letters, UNC paths, and the `\\?\` and `\\.\` prefixes (`\\?\` turns off Windows path-string parsing, per Microsoft). | **Covered:** Same path check, plus the same conditional OS layer (unverified). |
| symlinks and junctions | **Covered:** Resolve symlinks and NTFS junctions (reparse points) and reject targets outside the sandbox root. | **Covered:** Same path check, plus the same conditional OS layer (unverified). |
| Windows name tricks (reserved names, alternate data streams) | **Covered:** Reject reserved device names `CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9` and the superscript forms `COM¹ COM² COM³ LPT¹ LPT² LPT³`, with or without an extension (`NUL.txt` is equivalent to `NUL`), plus names ending in a space or period, and any name containing `:` (alternate data streams). | **Not covered by the OS layer:** these are naming rules, and no checked source says a restricted token or job object changes them. The same path check is still required. |
| check-then-use races | **Not covered:** A concurrent process could swap a file for a symlink between `resolve_in_sandbox` and `open()`. Re-checking just before use narrows the window but does not close it. | **Possibly covered, unverified:** An OS restriction could still block the swapped target, but only if the root's ACLs are configured for it. |
| a bug in the guard itself | **Not covered:** A flaw in `tools/_sandbox.py` could allow an escape. | **Possibly covered, unverified:** A configured OS restriction could act as a second line of defense. A restricted token's two-check rule (per Microsoft) means access needs both checks to pass, but confinement to one folder is not stated and depends on ACL setup (inference). |
| a bug in a tool that bypasses the guard | **Not covered:** If a tool calls `open()` or `Path.rename()` directly without calling the guard, the OS user's full permissions apply. | **Possibly covered, unverified:** Same condition as the guard-bug row. A job object alone is not documented as limiting file access. |
| effort to build and test | **Low:** Pure Python using `pathlib.Path` and `os.path`; easy to unit-test offline with `pytest` `tmp_path`. | **High:** Requires Win32 APIs or platform-specific containers, ACL setup on the sandbox root, and elevated or integration test setup. |
| portability across Windows and Linux | **High:** Standard Python `pathlib` works on Windows and Linux, with explicit checks for Windows-specific names. | **Low:** Windows restricted tokens, job objects and AppContainer do not exist on Linux, so each OS needs its own implementation. |

### Verification status

Checked on 2026-12-17 against Microsoft Learn (fetched pages):

- **Reserved names, extensions, superscripts, trailing space or period, `\\?\` and `\\.\` prefixes, reserved `:`:** confirmed on [Naming Files, Paths, and Namespaces](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file) (updated 2025-04-11). The page says "avoid" for the extension case. It defers alternate data stream details to the File Streams page, which was not read, so the exact ADS rules are **unverified**; rejecting every `:` is a conservative choice.
- **Restricted tokens:** [Restricted Tokens](https://learn.microsoft.com/en-us/windows/win32/secauthz/restricted-tokens) confirms the two access checks (enabled SIDs, then restricting SIDs; both must allow). It does not mention folders or ACL setup, so "confines a process to one folder only with matching ACLs" is an **inference**.
- **Job objects:** [Job Objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) describes limits such as working set, priority and time limits. It does not state any file or folder restriction, so none is claimed.
- **AppContainer:** [AppContainer Isolation](https://learn.microsoft.com/en-us/windows/win32/secauthz/appcontainer-isolation) (updated 2025-07-10) has only a general "File isolation" statement. How folder access is granted and which Windows editions support it are **not stated**, so neither is claimed.
- **Linux containers and user namespaces:** not checked; mentioned only as examples.

## Decision

**Decision:** Option A (path checks only).

The assistant only performs `list`, `read`, `summarize`, and `rename` on one user-selected folder and never executes user-supplied or model-supplied code. Option A covers the static path vectors (`..` traversal, absolute paths, symlinks and junctions, Windows name tricks) with simple, portable Python that is fast to test offline. It does not cover the check-then-use race, a guard bug, or a tool that bypasses the guard, and those three are accepted below. Option B's extra protection depends on ACL setup that the checked Microsoft pages do not describe, and it would add platform-specific complexity for this scope. Keeping the guard in a single module (`tools/_sandbox.py`) makes it straightforward to audit and test thoroughly.

- **Decision date:** 2026-12-17
- **Revisit when:** The project starts executing user-supplied or model-generated code, handles untrusted multi-tenant inputs, or when the learner wants to implement Option B as an extra learning step after the core project is complete.

## Accepted risks

Option A does **not** cover:
1. **check-then-use races**
2. **a bug in the guard itself**
3. **a bug in a tool that bypasses the guard**

These risks are accepted for this learning project. What the mitigations do and do not do:

- **Spec 05 (re-check before use):** For the race, the guard should be called as close as possible to the `open` or `rename`, and the final path re-checked right before use. This narrows the window but does **not** close it. Tests cannot prove a race is closed, so the race stays an accepted, unmitigated residual risk.
- **Spec 06 (hostile-path tests):** Offline tests in `tests/test_sandbox.py` reduce the chance of a guard bug (threat 2) by exercising edge cases in `tools/_sandbox.py`. They do not cover the race.
- **Spec 12 (least-privilege tool set):** No delete, write, or execute tool exists, which limits the damage if any of the three risks is hit. It does not stop a tool from bypassing the guard (threat 3); that is guarded by code review and by keeping the tool set to three tools that all call the guard.

## Consequences for the code and tests

- **`tools/_sandbox.py` stays the single gate:** All file tools must call `resolve_in_sandbox(root, user_path)` (which raises `SandboxError` on violation) rather than touching paths directly.
- **Spec 05 requirement traceability** (each requirement names its table row):
  - Reject `..` segments and verify containment → **`..` traversal**
  - Reject absolute paths, drive letters, UNC paths, and `\\?\` and `\\.\` prefixes → **absolute paths**
  - Resolve symlinks and NTFS junctions and verify target containment → **symlinks and junctions**
  - Reject reserved device names (including `COM¹`-style superscripts and `NUL.txt`-style extensions), names ending in a space or period, and any `:` → **Windows name tricks (reserved names, alternate data streams)**
  - Call the guard immediately before the filesystem call and re-check the final path → **check-then-use races** (narrows, does not close)
  - One guard module, every tool routed through it, no direct `open` or `rename` in tools → **a bug in a tool that bypasses the guard**
  - Keep the guard small and tested → **a bug in the guard itself**
- **`tests/test_sandbox.py`:** Must include hostile-path cases for `..`, absolute paths, symlinks, junctions, drive letters, `\\?\` prefixes, alternate data streams (ADS), reserved names (including `COM¹` and `NUL.txt`), and trailing space or period names.
- **If Option B is ever chosen:** A future spec must define the isolation mechanism per OS (for example a Windows restricted token plus ACLs on the sandbox root, or Linux namespaces), how the sandbox root's ACLs are configured, and how integration tests verify the OS boundary without breaking offline unit tests. It must first verify the unverified claims above against official documentation for the user's Windows edition.
