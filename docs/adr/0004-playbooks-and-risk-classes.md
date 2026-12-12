# ADR 0004: Only playbooks change the box or routers

Status: Accepted · 2026-12-12

## Context

The assistant must install services and configure LibreMesh nodes for people who cannot audit shell commands.

## Decision

Changes run only through reviewed YAML playbooks executed by a plain runner: typed inputs, preconditions, idempotent steps with check/apply/verify/rollback, a risk class and a role. R0 read-only runs freely; R1 needs an admin and one clear yes after a read-back; R2 also needs a spoken or typed code and a snapshot; R3 is never done by the agent. Every run is journaled.

## Consequences

New capabilities need a playbook and tests (E3), not a prompt change.

See [SPEC.md](../SPEC.md).
