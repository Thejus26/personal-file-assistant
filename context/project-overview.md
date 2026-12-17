# Project Overview: 02. ReAct-style research agent

- **Level:** Beginner
- **Status:** Complete
- **Part of:** Agentic AI Learning Projects (see `../../README.md`)

## Purpose
Learn how an agent reasons across multiple lookups, decides when it is done, and recovers from tool errors.

## Goal
Give the agent search and fetch tools and have it answer questions that need several lookups, for example: "Compare the populations of the three largest cities in Kerala."

## What you'll learn
- Reasoning traces (Thought -> Action -> Observation)
- Stopping conditions
- Handling tool errors

## Scope
**In scope**
- `search` and `fetch` (page retrieval) tools
- A ReAct-style loop that logs its reasoning trace
- Explicit stop conditions (answer found, step limit reached)
- Graceful handling of failed/empty tool calls

**Out of scope**
- Persistent memory, vector retrieval, multi-agent setups

## Suggested stack (to confirm when starting)
- Python, reusing the loop from project 01
- A search API plus an HTTP fetch/HTML-to-text step

## Deliverables
- Working research agent
- A small set of multi-hop test questions with the agent's traces
- Notes in `../README.md` on failures and lessons

## Depends on
`01-tool-calling-assistant` (core tool-calling loop).

## Open questions
- Which search API to use? **Resolved (S2-T4):** Tavily Search API (`docs/search-api.md`).
- How to limit page content passed back to the model? **Resolved:** `MAX_PAGE_CHARS` (6000), `MAX_OBSERVATION_CHARS` (8000), and `MAX_FETCH_BYTES` (1_000_000) in `src/assistant/config.py`; live runs showed these caps were not the bottleneck.
