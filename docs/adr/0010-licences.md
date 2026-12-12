# ADR 0010: Only openly licensed models, voices and sources in the public image

Status: Proposed (open decision 6) · 2026-12-12

## Context

LFM3 uses the LFM 1.0 licence; some Piper voices are non-commercial; some docs are share-alike.

## Decision

The public image ships only Apache/MIT/CC-BY models and voices; others are opt-in downloads. T1 defaults to Qwen3.5 2B. Corpus sources without redistribution rights, or whose share-alike terms the pack cannot meet, are linked rather than copied.

## Consequences

Licence checks run in the image and pack builds.

See [SPEC.md](../SPEC.md).
