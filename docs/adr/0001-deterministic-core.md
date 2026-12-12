# ADR 0001: Deterministic core; the model only phrases

Status: Accepted · 2026-12-12

## Context

A 0.8–2B model on a Raspberry Pi 5 cannot be trusted to decide what to do or which facts are true. Hermes Agent's full loop needs 64K context and takes minutes per turn on CPU (local-hermes measurements).

## Decision

An agent core decides every turn: a rules router, then a calibrated TF-IDF classifier, then knowledge lookups or playbooks. The writer model only turns retrieved facts into plain sentences.

## Consequences

Most turns need no model call. Quality depends on curated cards, data and playbooks more than on model size. The router needs a labelled utterance set (E2).

See [SPEC.md](../SPEC.md).
