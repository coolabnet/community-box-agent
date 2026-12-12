# ADR 0005: One signed knowledge pack and one embedding model for every tier

Status: Accepted · 2026-12-12

## Context

Document vectors are computed at build time; queries must be embedded with the same model.

## Decision

All tiers use multilingual-e5-small (v1). CI builds one signed, versioned SQLite pack from sources.yaml, with a licence gate and attribution page, pinned to a community-box commit. Boxes receive it in the image, on the USB kit, or as signed deltas.

## Consequences

Changing the embedding model means rebuilding the pack. T2 may add a reranker on top.

See [SPEC.md](../SPEC.md).
