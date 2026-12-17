# 16. Bounded Observations

- **Roadmap source**: `spec-roadmap.md`, Sprint 4 > Task 4.4 (subtasks 4.4.1 to 4.4.2)
- **Branch**: `feature/bounded-observations`
- **Estimate**: 2 h
- **Status**: Not started

## 1. Overview

Truncates every tool observation before it enters the message history, with a visible marker, so one large file or a long listing can never fill the model's context window.

Business value: bounded cost and predictable behavior. The marker also tells the model that it saw only part of the output, so it can say so in its answer.

Relation to the roadmap: Task 4.4, a small extension of the loop from specs 14 and 15. Merge these specs together.

## 2. Goals and Non-Goals

**Goals**
- One truncation point in the agent, applied to every observation.
- A marker that states how much was dropped.
- A warning log when truncation happens.

**Non-goals**
- Per-tool caps (the tools apply their own caps first: specs 09 and 10).
- Summarizing or compressing text.

## 3. Functional Requirements

1. After the agent obtains an observation (a tool's returned text, or the error text from spec 15), it truncates it to `max_observation_chars` characters.
2. When the text is longer than the limit, the stored text is the first `max_observation_chars` characters followed by `\n... [truncated, N more characters]`, where `N` is the number of characters removed. The wording is identical to spec 08 (duplicated by design: the structure file forbids `agent.py` from importing tool modules; see spec 08 section 10).
3. Text at or under the limit is stored unchanged, with no marker.
4. The truncated text, not the original, is stored in the history and sent to the model on every later call.
5. Truncation applies to error observations as well as successful ones.
6. The truncation function is a private helper `_truncate(text: str, max_chars: int) -> str` in `agent.py`, pure and without side effects. The `WARNING` log line is written by the caller (spec 17).
7. `tests/test_agent_truncation.py` covers: output one character under, exactly at, and one character over the limit; a very large output (1 million characters); the stored history holds the truncated text, not the original; the marker's `N` equals the removed count; an over-long error message is truncated; and the text sent to `FakeLLM` on the next call is the truncated text.

## 4. Non-Functional Requirements

- **Context control**: an observation never exceeds `max_observation_chars` plus the marker (about 40 characters; 8,000 plus the marker at the default).
- **Performance**: truncating 1 million characters takes under 10 ms and does not copy the text more than once.
- **Typing**: `mypy --strict` passes.

## 5. User Stories

**US-1: Huge output**
- Given a tool returns 50,000 characters
- When the agent stores the observation
- Then the history holds the first `max_observation_chars` characters and a marker stating how many were dropped.

**US-2: Honest summaries**
- Given a read result that ends with a truncation marker
- When the model summarizes
- Then it can see that its view of the file was partial (the prompt asks it to say so, spec 18).

## 6. Dependencies

- Specs 02 (`max_observation_chars`), 14 (agent loop), 15 (error text). Spec 08 defines the marker wording.
- Libraries: standard library.

## 7. Data Model and Key Entities

Constant: the marker template `"\n... [truncated, {n} more characters]"` (a private module constant in `agent.py`).

## 8. Interface Contracts

```python
def _truncate(text: str, max_chars: int) -> str: ...
```

Used inside the dispatch step of `Agent.run`; not part of the public API.

## 9. Edge Cases and Error Handling

- `max_chars` is at least 1 (the constructor validates it, spec 14).
- A string containing surrogate pairs or combining marks: counted in Python characters; a cut inside a combining sequence is accepted.
- An observation that already ends with the marker from a tool: it is a normal string and is cut again only if it is over the limit.
- An empty observation: stored as is.

## 10. Open Questions and Assumptions

- **Open**: whether the marker wording should live in one shared place (for example `models.py`) to remove the duplication with spec 08.
- **Assumption**: the default limit of 8,000 characters (spec 02) is tuned in spec 22 after live runs.

## 11. Milestones

1. **M1** (1 h): the `_truncate` helper and its use in the dispatch step.
2. **M2** (1 h): `tests/test_agent_truncation.py`.
