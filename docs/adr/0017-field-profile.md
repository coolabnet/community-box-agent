# ADR 0017: Pi 5 8GB is the field profile; 4GB is a lab floor test

Status: Accepted (owner decision, open decision 9 resolved) · 2026-12-12 · Supersedes [ADR 0006](0006-hardware-tiers.md)

## Context

The proposed test configuration differed from the pilot hardware.

## Decision

The pilot field configuration is a Pi 5 8GB with the T1 profile (Qwen3.5 2B, 8K context, speech and writer resident). All release gates and latency targets run on it, at p90. The 4GB T0 profile runs the same suites nightly in the lab; its results are reported, not gated. A fixed memory reserve and admission control protect recovery and control paths. T2, cross-box model serving and the T2 agent loop come after the pilot.

## Consequences

Field results and gate results describe the same machine. 4GB support stays a measured goal, not a pilot promise.

See [SPEC.md](../SPEC.md).
