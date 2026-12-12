# ADR 0001: Deterministic core; models phrase and suggest, the core decides

Status: Accepted · 2026-12-12 · Amended in v0.3 by [ADR 0011](0011-authority-chain.md)

## Context

A 0.8–2B model on a Raspberry Pi 5 cannot be trusted to decide what to do or which facts are true. Hermes Agent's full loop needs 64K context and takes minutes per turn on CPU (local-hermes measurements).

## Decision

An agent core decides every turn: a rules router, then a calibrated TF-IDF classifier, then knowledge lookups or a typed proposal for a playbook. Models only transcribe, embed, phrase and suggest. A suggestion is untrusted input; ADR 0011 defines who may authorize and execute.

Amended in v0.3: v0.2 also said the model could pick a playbook and fill its blanks, which contradicted this ADR. That sentence is withdrawn.

## Consequences

Most turns need no model call. Quality depends on curated cards, data, templates and playbooks more than on model size. The router needs a labelled utterance set (E2) with a held-out split.

See [SPEC.md](../SPEC.md).
