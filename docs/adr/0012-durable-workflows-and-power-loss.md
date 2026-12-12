# ADR 0012: Durable workflows and power-loss recovery

Status: Accepted · 2026-12-12 · Amends [ADR 0004](0004-playbooks-and-risk-classes.md)

## Context

A change can succeed, cut off the router, and lose power before the box records it. Idempotent steps do not say what happened. An SD card with Docker and a clock that resets does not survive frequent power cuts.

## Decision

Every playbook run is a state machine saved before each side effect: PREPARED → CONFIRMED → APPLYING → VERIFYING → COMPLETED, plus OUTCOME_UNKNOWN, RECOVERING, ROLLING_BACK, HUMAN_REQUIRED, and the end states CANCELLED, ROLLED_BACK and FAILED (an admin closes a HUMAN_REQUIRED run at the box). A transition table in the spec gives, for each state and event, what is saved first, what happens next and what approval it needs, including failed verification, retry limits, interrupted rollback, expired confirmations and recovery from HUMAN_REQUIRED. On restart the executor reconciles against the real device state. One change runs at a time. Moving back to safety needs no new yes; moving forward after a reboot does. The box then tells the user what happened. Dialogue state is separate and disposable.

The box has a read-only root with A/B slots, a separate data partition, SQLite in WAL mode with synchronous=FULL, and an RTC cell. Events are ordered by one journal-wide sequence, written in the same transaction as each event, next to a boot generation that each boot increments in one transaction. The boot id and the monotonic timer only time out approvals. M0 picks the boot disk by power-cut tests against these guarantees.

## Consequences

E3 injects an interruption at every transition and during every side effect, every recovery action and every undo. E5 runs 200 random power cuts.

See [SPEC.md](../SPEC.md).
