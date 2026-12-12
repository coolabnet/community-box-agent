# ADR 0003: No answer without a source the box can show

Status: Accepted · 2026-12-12

## Context

Users with low digital literacy cannot judge whether an answer is invented.

## Decision

Four layers in order: reviewed answer cards, structured facts, hybrid retrieval over a knowledge pack (FTS5 + sqlite-vec, threshold), allowlisted web only when online and after the user agrees. The writer returns JSON with cited chunk ids; a deterministic checker rejects answers that cite chunks not in context or contain numbers, commands, addresses or product names missing from the cited text. On failure the user gets the source passage itself. Below the threshold the agent says it has no source and offers web search or a person.

## Consequences

Answers can be less fluent, never less true. Card coverage is the main improvement lever.

See [SPEC.md](../SPEC.md).
