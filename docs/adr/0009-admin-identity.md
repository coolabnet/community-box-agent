# ADR 0009: Admin identity: pairing at the box plus a Telegram allowlist

Status: Proposed (open decision 1) · 2026-12-12

## Context

A messaging allowlist needs internet, but the box must work offline.

## Decision

The first admin pairs by reading a 6-digit code from the box, which gives their phone browser a device key. Allowlisted Telegram numbers can enrol more devices when online. Admin rights are a list kept by the agent core.

## Consequences

Gate G1 needs this confirmed.

See [SPEC.md](../SPEC.md).
