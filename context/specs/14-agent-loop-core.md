# 14. Agent Loop Core and Dispatch

- **Roadmap source**: `spec-roadmap.md`, Sprint 4 > Task 4.2 (subtasks 4.2.1 to 4.2.4)
- **Branch**: `feature/agent-loop-core`
- **Estimate**: 6.5 h
- **Status**: Not started

## 1. Overview

The `Agent` class in `agent.py`: it keeps the message history, calls the LLM, executes the tool requests in each reply through the registry, appends the results, and repeats until the model gives a final answer.

Business value: this is the loop that turns a user request such as "summarize `notes.txt` and rename it" into a series of safe tool calls.

Relation to the roadmap: second task of Sprint 4. Specs 15 to 17 extend it; spec 19 drives it.

## 2. Goals and Non-Goals

**Goals**
- A correct, readable loop with a valid history at every step.
- Handle one or several tool requests per reply and several turns in a row.

**Non-goals**
- Catching tool failures, observation truncation, logging (specs 15, 16 and 17 add them; the loop structure here leaves room for them).
- Streaming, memory beyond the in-process history, multiple agents.

## 3. Functional Requirements

1. `Agent.__init__(self, llm: LLMClient, registry: ToolRegistry, *, system_prompt: str, max_iterations: int, max_observation_chars: int)`. `agent.py` imports `LLMClient` (protocol), `models`, `tools.registry`, `config` and `errors`; it does not import `cli` or any individual tool module.
2. `max_iterations` and `max_observation_chars` must be at least 1, otherwise `ValueError`. `system_prompt` must not be empty.
3. `history` is a read-only property returning a `tuple[Message, ...]`. `reset()` clears it.
4. `run(user_input: str) -> str`: raises `ValueError` if `user_input` is empty or whitespace only; otherwise appends `Message.user(user_input)`.
5. The loop is a bounded `for` over at most `max_iterations` iterations. One iteration is exactly one call to `llm.send(history, registry.schemas(), system_prompt)`. The behavior when the bound is reached is specified in spec 15.
6. When the reply has no tool requests, the loop appends `Message.assistant(response.text)` and returns `response.text`.
7. When the reply has tool requests, the loop first appends `Message.assistant(response.text, response.tool_requests)`, then executes each request in the order given, appending `Message.tool(ToolResult(...))` after each, before the next model call.
8. A tool result's `tool_call_id` equals the request's `id`. `content` is the string returned by `registry.execute(name, arguments)`.
9. Requests in one reply are executed one after another, never in parallel.
10. Every request gets exactly one result, even if an earlier request in the same reply failed (the failure handling is spec 15; until it exists, an exception propagates and the test for it is added there).
11. If `llm.send` raises an `LLMError`, the history is restored to its state before `run` was called, so a retry starts clean.
12. `assert_history_valid(agent.history)` passes after every scenario.
13. `tests/test_agent_core.py` and `tests/test_agent_dispatch.py` use `FakeLLM` and a small test registry (an echo tool) and cover: direct answer, no tool; one tool call then answer; two tool calls in one reply; tool calls over three consecutive replies; the exact messages sent to the LLM on each call (history grows as expected); the system prompt and schemas are passed each time; `reset()`; empty input; constructor validation; an `LLMError` leaves the history as before `run`; and a list -> read -> answer run with the real tools on the `sandbox` fixture.

## 4. Non-Functional Requirements

- **Boundedness**: no code path calls the LLM more than `max_iterations` times per `run`.
- **Immutability**: callers can never change the agent's history through the returned tuple.
- **Performance**: loop overhead (excluding the LLM and tools) is under 5 ms per iteration.
- **Typing**: `mypy --strict` passes.
- **Isolation**: the agent knows nothing about files; it works with any registry.

## 5. User Stories

**US-1: Direct answer**
- Given a model that answers without tools
- When the user asks "What can you do?"
- Then `run` returns the text and the history holds the user and assistant messages.

**US-2: Multi-step task**
- Given a model that requests `list_files`, then `read_file`, then answers
- When `run` executes
- Then both tools run in order, each with a matching result in the history, and the final text is returned.

**US-3: Several requests in one turn**
- Given a reply asking for two `read_file` calls
- When the loop dispatches them
- Then two tool messages follow the assistant message, in the same order.

## 6. Dependencies

- Specs 02, 03, 07, 13 (the protocol; `FakeLLM` is enough for tests), 12 (for the real-tools test).
- Libraries: standard library.

## 7. Data Model and Key Entities

`Agent` state: `_history: list[Message]` (private), configuration values. Constants: none (limits come from `Settings`).

## 8. Interface Contracts

```python
class Agent:
    def __init__(self, llm: LLMClient, registry: ToolRegistry, *, system_prompt: str,
                 max_iterations: int, max_observation_chars: int) -> None: ...
    @property
    def history(self) -> tuple[Message, ...]: ...
    def reset(self) -> None: ...
    def run(self, user_input: str) -> str: ...
```

## 9. Edge Cases and Error Handling

- A reply with both text and tool requests: the text is kept in the assistant message; the loop continues.
- A reply with tool requests but empty text: allowed.
- The same tool and arguments requested twice in a row: executed both times (a repeat-call guard is not in the sources; see section 10).
- `run` called again after a final answer: the history continues (a conversation); use `reset()` to start over.
- A tool name containing odd characters: passed to the registry unchanged; the registry bounds its error text.
- Keyboard interrupt during `run`: not caught here; the history may end after an assistant message with unanswered requests. The CLI discards the agent state after an interrupt (spec 19).

## 10. Open Questions and Assumptions

- **Assumption**: until spec 15 lands, a `ToolError` from the registry propagates out of `run`. Specs 14, 15 and 16 should be merged in the same release.
- **Open**: whether to add a guard against repeating the same failing call. The sources do not ask for it; spec 22 reviews real runs for the need.
- **Assumption**: the system prompt text lives in `agent.py` (spec 18) and is passed in by the caller, so tests can use a short prompt.

## 11. Milestones

1. **M1** (1.5 h): constructor, history, `reset`, no-tool path.
2. **M2** (2 h): dispatch cycle with ordered results.
3. **M3** (1.5 h): several requests per reply, consecutive turns, rollback on `LLMError`.
4. **M4** (1.5 h): tests, including the real-tools run.
