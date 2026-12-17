# 04. Sandbox Enforcement Decision

- **Roadmap source**: `spec-roadmap.md`, Sprint 2 > Task 2.1 (subtasks 2.1.1 to 2.1.2)
- **Branch**: `feature/sandbox-decision`
- **Estimate**: 2 h
- **Status**: Not started

## 1. Overview

Settle the overview's first open question before any guard code is written: is the sandbox enforced by path checks alone, or by path checks plus an operating-system-level restriction? The result is a short written comparison and a recorded decision that spec 05 then implements.

Business value: the whole project is about giving an agent real permissions safely. Choosing the strength of the boundary on purpose, with the threats written down, is the learning outcome, and it prevents building the wrong guard.

Relation to the roadmap: first task of Sprint 2. Spec 05 cannot be finished without it.

## 2. Goals and Non-Goals

**Goals**
- A comparison of the two approaches against named threats.
- One recorded decision, with its consequences for the code and the tests.

**Non-goals**
- Writing any guard code (spec 05) or tests (spec 06).
- Implementing an OS-level restriction. If the decision chooses one, a new spec is added for it.

## 3. Functional Requirements

1. A file `docs/sandbox-decision.md` is created (the location is inferred; the roadmap does not name one).
2. It compares two options: **A** path checks only (a guard in code, as designed in spec 05) and **B** path checks plus an OS-level restriction (for example running the tool code under a restricted account, container or job object).
3. The comparison table has one row per threat and, for each option, whether it is covered and how: `..` traversal; absolute paths; symlinks and junctions; Windows name tricks (reserved names, alternate data streams); check-then-use races; a bug in the guard itself; a bug in a tool that bypasses the guard; effort to build and test; portability across Windows and Linux.
4. The document ends with a **Decision** section: the chosen option, the reasons in at most five sentences, and the risks accepted.
5. **Assumed outcome for the rest of the specs: option A.** The residual risks of A (the race, a guard bug) are written as accepted risks and mitigated by tests (spec 06) and the least-privilege tool set (spec 12).
6. `context/project-overview.md` open question "How to enforce the sandbox" is changed to "Resolved" with a pointer to `docs/sandbox-decision.md`.
7. `context/project-structure.md` section 6 drops that open decision and, if the decision is B, adds the new module or component required.
8. If the decision is B, the document also lists what a new spec must cover (platform, tooling, how tests would verify it); no code is written in this task.

## 4. Non-Functional Requirements

- **Clarity**: the document is readable in under 10 minutes and each claim names a threat, not a feeling.
- **Traceability**: every later guard requirement in spec 05 can be traced to a row in the table.
- **Honesty**: threats that the chosen option does not cover are stated as such.

## 5. User Stories

**US-1: Understand the boundary**
- Given a reader new to the project
- When they open `docs/sandbox-decision.md`
- Then they can say which attacks the guard stops, which it does not, and why that was accepted.

**US-2: Unblock implementation**
- Given the decision is recorded
- When a developer starts spec 05
- Then no open question about enforcement remains.

## 6. Dependencies

- Spec 02 (the sandbox root and `SandboxError` are known).
- Input: `context/project-overview.md` open question 1.
- External: none (the comparison is based on documented platform behavior; any claim about OS features is checked against official documentation with `/research` before it is written).

## 7. Data Model and Key Entities

Not applicable. The artifact is a Markdown document.

## 8. Interface Contracts

Required headings in `docs/sandbox-decision.md`: `Context`, `Options`, `Threat comparison`, `Decision`, `Accepted risks`, `Consequences for the code and tests`.

## 9. Edge Cases and Error Handling

- The decision is later reversed: the document records its date and a "Revisit when" line (for example "if the project starts executing user-supplied code").
- A claimed OS capability turns out to be unavailable on the user's Windows edition: the claim is removed or marked unverified.
- Disagreement between the document and the code after implementation: spec 23 reconciles them.

## 10. Open Questions and Assumptions

- **Assumption**: option A is chosen (see requirement 5). The overview leaves it open, and the roadmap gives no deadline.
- **Open**: whether the learner wants option B as an extra learning step after the project is otherwise complete.

## 11. Milestones

1. **M1** (1.5 h): comparison table and decision text.
2. **M2** (0.5 h): update `project-overview.md` and `project-structure.md`.
