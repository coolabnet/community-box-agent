# ADR 0003: No answer without a source the box can show

Status: Superseded by [ADR 0016](0016-grounding-cards-facts-first.md) · 2026-12-12

## Context

Users with low digital literacy cannot judge whether an answer is invented.

## Decision (v0.2, superseded)

Four layers in order: reviewed answer cards, structured facts, hybrid retrieval over a knowledge pack, allowlisted web. The writer returned JSON with cited chunk ids, and a word-matching checker rejected answers whose numbers, commands, addresses or product names were missing from the cited text.

## Why it was superseded

A word-matching checker cannot verify truth: a negation or a changed order passes it, computed numbers always fail it, and translation changes number formats. v0.2 claimed the checker guaranteed correctness; that claim is withdrawn. "No answer without a source" still holds. ADR 0016 limits the writer to low-consequence explanations and checks each sentence before it is spoken.

See [SPEC.md](../SPEC.md).
