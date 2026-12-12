# ADR 0016: Steps, numbers and compatibility come from reviewed sources; the writer only explains

Status: Accepted · 2026-12-12 · Supersedes [ADR 0003](0003-grounding.md)

## Context

A word-matching checker catches some errors but cannot verify truth. The people using the box cannot judge whether an instruction is right.

## Decision

Physical steps, numbers, compatibility and live state come only from reviewed cards, structured facts, deterministic calculators and templates. The writer explains concepts and services only (J1, J6). It returns `{cited_chunk_ids, sentences[]}`; with no valid citation, nothing is released. Each sentence is checked as it completes and fails by type, whatever the cited text says, if it holds a number, a compatibility claim or an operational claim (an instruction, setting, command or address). Only passing sentences are spoken. At the first failure the writer stops, and the user gets a reviewed card or template in their own language, or "I don't have a source" and a person. J2 is a calculator plus a draft that a facilitator reviews before anyone buys equipment.

## Consequences

The writer can still word an explanation badly; that risk is accepted only for low-consequence answers. Cards and templates are the main improvement lever. E1 reports the correct-answer rate, citation precision and unsupported answers separately, and includes adversarial cases: negations, mixed questions and misplaced quantities.

See [SPEC.md](../SPEC.md).
