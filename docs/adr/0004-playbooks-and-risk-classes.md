# ADR 0004: Only playbooks change the box or routers

Status: Accepted · 2026-12-12 · Amended in v0.3 by [ADR 0012](0012-durable-workflows-and-power-loss.md) and [ADR 0013](0013-risk-classes-by-recovery.md)

## Context

The assistant must install services and configure LibreMesh nodes for people who cannot audit shell commands.

## Decision

Changes run only through reviewed YAML playbooks: typed inputs, preconditions, steps with check/apply/verify/recover, a risk class and a role. A privileged executor runs them as durable workflows (ADR 0012). Risk classes follow how a change can be undone (ADR 0013). Every run is journaled.

Amended in v0.3: v0.2 relied on idempotent steps to survive a power cut and put router flashing in a class with snapshot and rollback. Both are withdrawn: idempotency does not cover a change that cuts off the device, and a flash cannot be rolled back.

## Consequences

New capabilities need a playbook and tests (E3, including power-cut injection), not a prompt change.

See [SPEC.md](../SPEC.md).
