# ADR 0005: One signed knowledge pack and one embedding model for every tier

Status: Accepted · 2026-12-12 · Amended in v0.3

## Context

Document vectors are computed at build time; queries must be embedded with the same model. Community notes change on the box, but the pack is built centrally.

## Decision

All tiers use multilingual-e5-small (v1). CI builds one signed, versioned SQLite pack from sources.yaml, with a licence gate, an attribution page, "applies to" tags on chunks and a manifest of schema and model versions, pinned to a community-box commit. In the pilot, packs are replaced whole (USB kit or signed download); deltas come after the pilot. Community notes and the J2 plan live in a separate mutable community store, never in the pack.

## Consequences

Changing the embedding model means rebuilding the pack. Updating or rolling back the pack never touches community notes.

See [SPEC.md](../SPEC.md).
