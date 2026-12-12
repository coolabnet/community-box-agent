# ADR 0006: Pi 5 4GB is the floor; the pilot buys 8GB

Status: Accepted (pilot hardware is open decision 9) · 2026-12-12

## Context

The T0 memory budget is about 3.7 GB with the assistant using about 2.25 GB, leaving about 1 GB for services.

## Decision

Tier profiles (T0 Pi 5 4GB, T1 8–16GB boards, T2 NUC/K11) choose models, context and residency. Parakeet unloads under memory pressure; SearXNG and the Hermes gateway run only when needed. The pilot buys Pi 5 8GB boxes and keeps one 4GB box in the lab as the tested floor.

## Consequences

All figures are estimates until M0 measures them on real hardware.

See [SPEC.md](../SPEC.md).
