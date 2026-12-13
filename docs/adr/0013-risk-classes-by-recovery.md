# ADR 0013: Risk classes follow how a change can be undone, with R2-H for flashing

Status: Accepted · 2026-12-12 · Amends [ADR 0004](0004-playbooks-and-risk-classes.md)

## Context

v0.2 put flashing, mesh key changes and service removal in one class with a snapshot and rollback. A snapshot cannot restore an unreachable router, and a flash cannot be rolled back, so the criterion "0 non-reversible runs" failed by design.

## Decision

- R0 read-only: runs freely; visitors see public information only.
- R1 reversible on the box (install or remove a bundle, data kept): admin plus one single-use yes.
- R2 disruptive (node name, mesh SSID or key): yes plus the box button, verified node identity, timed auto-revert on the node; a mesh-wide change is one migration over every node.
- R2-H guided, not reversible by the box (flashing): yes plus the box button, only for a router revision whose recovery procedure was proven on the bench and by a representative champion, who recovers a deliberately failed flash alone, offline, with only the kit and the guide, before gate G2 passes; recovery steps shown first. A failed or uncertain flash goes straight to guided cable recovery and is never retried; flashing again is a new run with a new yes.
- R3 never by agent.

## Consequences

Success criteria count R1/R2 runs (must complete, roll back or revert) separately from R2-H runs (must complete or end in the proven recovery). Adding a router revision means proving its recovery first.

See [SPEC.md](../SPEC.md).
